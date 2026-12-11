import hashlib
import io
import json
from pathlib import Path
import re
import shlex
import tempfile
import unittest
from unittest.mock import patch
import wave

from scripts import prepare_41_sampler_native as native, prepare_41_sampler_review as review
from scripts import sampler_41_archive as archive, sampler_41_assets as assets
from scripts import verify_3080_show_41 as show
from touchdesigner.sampler_41_sequencer import PodcastSequencer


class PrivateSamplerTests(unittest.TestCase):
    def test_review_embeds_untrusted_caption_as_json_text(self):
        text = "A literal </script> in a caption."
        page = review.render_page({"title": "Fixture", "captions": [{"text": text}]}).decode()
        marker = re.search(r'<script id="review-data" type="application/json">(.*?)</script>', page)[1]
        self.assertNotIn("<", marker)
        self.assertEqual(json.loads(marker)["captions"], [{"text": text}])
        self.assertIn("default-src 'none'", page)

    def test_pcm_slices_stay_complete_with_one_second_of_zeroes(self):
        origin = io.BytesIO()
        frames = [bytes([sample]) * 4 for sample in range(1, 5)]
        with wave.open(origin, "wb") as audio:
            audio.setparams((2, 2, 48_000, 0, "NONE", "not compressed"))
            audio.writeframes(b"".join(frames))
        origin.seek(0)
        with wave.open(origin, "rb") as audio:
            result = b"".join(review.pcm_blocks(audio, [(2, 2), (0, 1)]))
        self.assertEqual(result, frames[2] + frames[3] + bytes(48_000 * 4) + frames[0])

    def test_approval_must_match_exact_receipt_and_absence_cannot_apply(self):
        digest = hashlib.sha256(b"the reviewed fixture receipt").hexdigest()
        self.assertFalse(assets.gate_approval(digest, None, apply=False))
        self.assertTrue(assets.gate_approval(digest, digest.upper(), apply=True))
        with self.assertRaisesRegex(show.CheckError, "real listening approval"):
            assets.gate_approval(digest, None, apply=True)
        with self.assertRaisesRegex(show.CheckError, "does not match"):
            assets.gate_approval(digest, "0" * 64, apply=True)

    def test_previews_and_blocked_apply_do_not_write_outputs(self):
        digest = "a" * 64
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            player = {"duration_ms": 831_040, "captions": [{}] * 199}
            receipt = {"stories": 9, "duration_ms": 831_040}
            with patch.object(review, "review_context", return_value=({}, {}, player, [(0, 1)] * 9)):
                self.assertEqual(review.prepare(root, "fixture.json", "listen")["local_files_written"], 0)
            with patch.object(native, "check_review", return_value=({}, {}, receipt, "", [], digest, digest)):
                self.assertEqual(native.prepare(root, "fixture.json", "listen", "native")["local_files_written"], 0)
                with self.assertRaisesRegex(show.CheckError, "real listening approval"):
                    native.prepare(root, "fixture.json", "listen", "native", apply=True)
            self.assertEqual(list(root.iterdir()), [])

    def test_fresh_private_labels_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(show.CheckError, "fresh"):
                review.output_target(root, "../outside")
            target = review.output_target(root, "existing")
            target.mkdir(parents=True)
            with self.assertRaisesRegex(show.CheckError, "already exists"):
                review.output_target(root, "existing")

    def test_rebasing_preserves_prompt_and_moves_each_absolute_gate(self):
        scene = {"narration_id": "s", "scene_id": "s--cue", "start_ms": 52_000, "end_ms": 57_000,
                 "duration_ms": 5000, "semantic_latest_ms": 58_000, "grounding": {}, "prompt": {"seed": 42},
                 "speech_anchor": {"not_before_ms": 51_000},
                 "material_gates": [{"start_ms": 50_500, "end_ms": 51_500, "not_before_ms": 51_500}]}
        captions = [{"narration_id": "s", "start_ms": 50_200, "end_ms": 51_500, "speech_end_ms": 51_200,
                     "text": "A fixture caption."}]
        got, shifted = assets.project_clock({"scenes": [scene], "captions": captions},
                                            [{"narration_id": "s", "start_ms": 1000}],
                                            {"s": {"start_ms": 50_000}})
        self.assertEqual(got[0]["start_ms"], 3000)
        self.assertEqual(got[0]["speech_anchor"]["not_before_ms"], 2000)
        self.assertEqual(got[0]["material_gates"][0]["not_before_ms"], 2500)
        self.assertEqual(got[0]["prompt"], scene["prompt"])
        self.assertNotIn("semantic_boundary", got[0])
        self.assertEqual(scene["start_ms"], 52_000)
        self.assertEqual(shifted[0]["speech_end_ms"], 2200)
        self.assertEqual(shifted[0]["text"], captions[0]["text"])

    def test_serialized_menu_keeps_caption_titles_as_labels(self):
        original = '772804879 Storychoice "Jump to Story" 1 1 0 0 1 1 1 2 0 "" "" Playlist 4097 136 '
        original += " ".join(f'story{i} "Old {i}"' for i in range(1, 137)) + " 29\nKeep 1 2\n"
        result = archive.new_menu(original, ['A "new" title', "A second"])
        self.assertEqual(shlex.split(result.splitlines()[0])[16:],
                         ["2", "story1", '001. A "new" title', "story2", "002. A second", "29"])
        self.assertTrue(result.endswith("Keep 1 2\n"))
        self.assertEqual(archive.par("?\nend 0 500\n?\n", "end", "401"), "?\nend 0 401\n?\n")

    def test_partial_native_expansion_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(archive, "native_tool"):
            toe = Path(folder) / "fixture.toe"
            Path(str(toe) + ".dir").mkdir()
            Path(str(toe) + ".toc").write_text(".build\n", encoding="utf-8")
            with self.assertRaisesRegex(show.CheckError, "Incomplete"):
                archive.expand(toe)

    def test_sampler_keeps_holds_and_never_previews_incoming_story(self):
        plan = {
            "episode_id": "what-we-carry-home-s01", "duration_ms": 831_040,
            "project_variant": "3080", "story_transition_policy": "continuous_post_onset_crossfade",
            "hold_visual_gaps_edition": True, "all_join_interpolation_edition": True, "five_second_opening_edition": True,
            "prompt_policy": {"minimum_scene_duration_ms": 5000}, "story_crossfade_ms": 3000,
            "playlist_stories": [], "scenes": [], "captions": [], "visual_carry_intervals": [],
        }
        at = 0
        for number in range(1, 10):
            key = f"s{number}"
            duration, gap = (92_000, 1000) if number < 9 else (87_040, 0)
            end = at + duration + gap
            plan["playlist_stories"].append({"number": number, "narration_id": key, "start_ms": at,
                "end_ms": end, "content_end_ms": end - gap, "gap_after_ms": gap,
                "duration_ms": duration + gap, "narration_duration_ms": duration})
            for i in range(5):
                start = at + i * 5000
                plan["scenes"].append({"narration_id": key, "scene_id": f"{key}--{i}", "start_ms": start,
                    "end_ms": start + 5000, "duration_ms": 5000, "semantic_latest_ms": start + 5000,
                    "role": "scene" if i else "story_opening", "material_gates": [],
                    "prompt": {"chunks": [{"text": "Fixture image"}], "seed": 1}})
            plan["visual_carry_intervals"].append({"start_ms": at + 25_000, "end_ms": end})
            for i in range(23 if number == 9 else 22):
                start = at + i * 1000
                plan["captions"].append({"caption_id": f"{key}--c{i}", "start_ms": start,
                                         "end_ms": start + 500, "text": "Fixture caption"})
            at = end
        plan["sampler_inventory"] = {"stories": 9, "scenes": 45, "captions": 199, "duration_ms": at}
        seq = PodcastSequencer(plan)
        layers = lambda ms: {p.scene_id for p in seq.at(ms, crossfade_ms=3000).prompt_layers}
        self.assertEqual(layers(92_999), {"s1--4"})
        self.assertEqual(layers(93_500), {"s1--4", "s2--0"})
        self.assertEqual(seq.neutral_mix_at(92_500), 0)
        self.assertIsNone(seq.at(92_500).caption_id)
        self.assertEqual(layers(831_039), {"s9--4"})
        seq.loop_carry_enabled = True
        self.assertEqual(layers(500), {"s9--4", "s1--0"})
        seq.loop_enabled = False
        self.assertEqual(layers(500), {"s1--0"})
        # The same native helper and sequencer accept a different reviewed
        # size. The last story has no extra one-second gap in either edition.
        plan["playlist_stories"] = short_stories = plan["playlist_stories"][:3]
        short_stories[-1]["end_ms"] = short_stories[-1]["content_end_ms"]
        short_stories[-1]["gap_after_ms"] = 0
        short_stories[-1]["duration_ms"] -= 1000
        plan["duration_ms"] = short_stories[-1]["end_ms"]
        plan["scenes"] = plan["scenes"][:15]
        plan["captions"] = plan["captions"][:66]
        plan["visual_carry_intervals"] = plan["visual_carry_intervals"][:3]
        plan["visual_carry_intervals"][-1]["end_ms"] = plan["duration_ms"]
        with self.assertRaisesRegex(ValueError, "cue inventory"):
            PodcastSequencer(plan)
        plan["sampler_inventory"] = {"stories": 3, "scenes": 15, "captions": 66, "duration_ms": 278_000}
        shortened = PodcastSequencer(plan)
        self.assertEqual(shortened.duration_ms, 278_000)
        self.assertEqual(shortened.navigate(0, -1), 186_000)
        plan["scenes"][0]["material_gates"] = [{"not_before_ms": 1}]
        with self.assertRaisesRegex(ValueError, "spoken cue"):
            PodcastSequencer(plan)


if __name__ == "__main__":
    unittest.main()
