from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from home_podcast.storytelling_quality import content_digest
from scripts import build_41_story_index as index


class StoryIndexTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.editorial_path = self.root / index.PRIVATE_ROOT / "fixture-review.json"
        self.editorial = {
            "format": index.FORMAT, "playlist_sha256": index.show.PLAYLIST_SHA,
            "stories": [], "sampler": {"title": "Fixture set", "status": "approved_by_user", "cues": []},
        }
        self.write("config/themes.json", {"themes": [{"slug": slug} for slug in index.THEME_LABELS]})
        self.narrations = []
        self.rows = []
        elapsed = 0
        for n, duration in enumerate((120_000, 185_000, 160_000, 175_000), 1):
            key = f"fixture-{n}"
            source_id = f"fixture-source-{n}"
            title = f"Fixture story {n}"
            text = "I lived in Old Harbor with my aunt. I remembered her cooking."
            source = {
                "narration_id": key, "source_story_id": source_id,
                "story_text": text, "source_completeness": "end_missing",
            }
            adaptation = {
                "narration_id": key, "source_story_id": source_id, "title": title,
                "sections": [{"section_id": "part1", "text": text}],
            }
            review = {
                "contract_version": 1, "narration_id": key,
                "decision": "approved_personal_story", "reason": "Fixture review",
                "reviewed_by": "fixture",
                "source_job_sha256": content_digest(source), "adaptation_sha256": content_digest(adaptation),
                "approved_section_ids": ["part1"], "reviewed_analysis": {
                    "summary": "A family memory.",
                    "narrator_evidence": "I lived in Old Harbor with my aunt.",
                    "personal_experience_evidence": "I remembered her cooking.",
                    "locations": [{"name": "Old Harbor", "evidence_excerpt": "in Old Harbor with my aunt."}]
                    if n != 3 else [],
                },
            }
            directory = f"narrations/real-december/{key}"
            for filename, value in (("adaptation.json", adaptation), ("source-job.json", source),
                                    ("personal-story-review.json", review)):
                self.write(f"{directory}/{filename}", value)
            self.narrations.append((directory, source, adaptation, review))
            self.rows.append({
                "number": n, "narration_id": key, "title": title, "start_ms": elapsed,
                "content_end_ms": elapsed + duration, "narration_duration_ms": duration,
                "gap_after_ms": 1000,
            })
            self.editorial["stories"].append({
                "id": key, "theme_slugs": ["family-inheritance", "objects-food-rituals"],
                "source_job_digest": content_digest(source), "adaptation_digest": content_digest(adaptation),
                "title": "Do not use this title", "in_ms": 99, "places": ["Do not use this place"],
                "source_review": "not-a-file.json",
            })
            elapsed += duration + 1000
        self.editorial["sampler"]["cues"] = [
            {"id": self.rows[i - 1]["narration_id"], "program_note": "Fixture cue", "set_in_ms": 99}
            for i in (2, 4, 1, 3)
        ]
        self.write(self.editorial_path, self.editorial)
        self.manifest = {
            "stories": self.rows, "duration_ms": elapsed, "audio": {}, "audio_sha256": {}, "plans": {},
        }
        scene_counts = Counter({row["narration_id"]: 3 for row in self.rows})
        caption_counts = Counter({row["narration_id"]: 11 for row in self.rows})
        loader = patch.object(index, "load_playback",
                              return_value=(self.manifest, scene_counts, caption_counts, {}))
        loader.start()
        self.addCleanup(loader.stop)

    def write(self, path, data):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_rebuild_uses_approved_metadata_and_recomputes_all_cues(self):
        data = index.build_data(self.root, self.editorial)
        self.assertEqual(data["show_duration_ms"], 644_000)
        self.assertEqual([s["number"] for s in data["stories"]], [1, 2, 3, 4])
        self.assertEqual(data["stories"][0]["title"], "Fixture story 1")
        self.assertEqual(data["stories"][0]["places"], ["Old Harbor"])
        self.assertEqual(data["stories"][2]["places"], [])
        self.assertEqual(data["stories"][0]["in_ms"], 0)
        self.assertEqual(data["stories"][0]["archive_flag"], "Ending missing")
        sampler = data["sampler"]
        self.assertEqual(sampler["duration_ms"], 643_000)
        self.assertEqual(sampler["status"], "awaiting cue-sheet review")
        self.assertEqual(sampler["trailing_gap_ms"], 0)
        self.assertEqual([cue["number"] for cue in sampler["cues"]], [2, 4, 1, 3])
        self.assertEqual([cue["set_in_ms"] for cue in sampler["cues"]], [0, 186_000, 362_000, 483_000])
        for cue in sampler["cues"]:
            self.assertEqual(cue["set_out_ms"] - cue["set_in_ms"], cue["out_ms"] - cue["in_ms"])

    def test_preview_is_read_only_and_apply_refuses_existing_label(self):
        before = self.editorial_path.read_bytes()
        preview = index.prepare(self.root, self.editorial_path, "fixture-output")
        output = self.root / preview["output"]
        self.assertFalse(output.parent.exists())
        self.assertEqual(preview["local_files_written"], 0)
        applied = index.prepare(self.root, self.editorial_path, "fixture-output", apply=True)
        self.assertEqual(applied["local_files_written"], 1)
        self.assertEqual(applied["sha256"], preview["sha256"])
        self.assertEqual(applied["sha256"], index.h.sha(output))
        self.assertEqual(list(output.parent.iterdir()), [output])
        saved = output.read_bytes()
        with self.assertRaisesRegex(index.IndexErrorDetail, "already exists"):
            index.prepare(self.root, self.editorial_path, "fixture-output", apply=True)
        self.assertEqual(output.read_bytes(), saved)
        self.assertEqual(self.editorial_path.read_bytes(), before)

    def test_wrong_edition_or_incomplete_theme_coverage_is_held(self):
        for change, message in (
            ({"playlist_sha256": "0" * 64}, "exact approved"),
            ({"stories": self.editorial["stories"][1:]}, "one theme assignment"),
            ({"stories": self.editorial["stories"][:-1] + self.editorial["stories"][:1]}, "repeated"),
        ):
            with self.subTest(message=message):
                with self.assertRaisesRegex(index.IndexErrorDetail, message):
                    index.build_data(self.root, {**self.editorial, **change})

    def test_invalid_or_stale_theme_labels_are_held(self):
        editorial = deepcopy(self.editorial)
        editorial["stories"][0]["theme_slugs"] = ["unsupported-theme"]
        with self.assertRaisesRegex(index.IndexErrorDetail, "reviewed theme slugs"):
            index.build_data(self.root, editorial)
        editorial = deepcopy(self.editorial)
        editorial["stories"][0]["source_job_digest"] = "0" * 64
        with self.assertRaisesRegex(index.IndexErrorDetail, "theme labels are not bound"):
            index.build_data(self.root, editorial)

    def test_changed_source_or_unproven_location_is_held(self):
        directory, source, _, review = self.narrations[0]
        self.write(f"{directory}/source-job.json", {**source, "story_text": source["story_text"] + " Changed."})
        with self.assertRaisesRegex(index.IndexErrorDetail, "personal-story review"):
            index.build_data(self.root, self.editorial)
        self.write(f"{directory}/source-job.json", source)
        forged = deepcopy(review)
        forged["reviewed_analysis"]["locations"][0]["evidence_excerpt"] = "Not in the archived story."
        self.write(f"{directory}/personal-story-review.json", forged)
        with self.assertRaisesRegex(index.IndexErrorDetail, "personal-story review"):
            index.build_data(self.root, self.editorial)

    def test_repeated_source_is_held_even_under_different_narration_ids(self):
        directory, source, adaptation, review = self.narrations[2]
        duplicate_source = self.narrations[0][1]["source_story_id"]
        source = {**source, "source_story_id": duplicate_source}
        adaptation = {**adaptation, "source_story_id": duplicate_source}
        review = {**review, "source_job_sha256": content_digest(source), "adaptation_sha256": content_digest(adaptation)}
        self.write(f"{directory}/source-job.json", source)
        self.write(f"{directory}/adaptation.json", adaptation)
        self.write(f"{directory}/personal-story-review.json", review)
        self.editorial["stories"][2].update(source_job_digest=content_digest(source),
                                            adaptation_digest=content_digest(adaptation))
        with self.assertRaisesRegex(index.IndexErrorDetail, "repeats an archive source"):
            index.build_data(self.root, self.editorial)

    def test_short_or_out_of_scope_sampler_is_held(self):
        editorial = deepcopy(self.editorial)
        editorial["sampler"]["cues"] = editorial["sampler"]["cues"][:1]
        with self.assertRaisesRegex(index.IndexErrorDetail, "10 to 15 minutes"):
            index.build_data(self.root, editorial)
        editorial["sampler"]["cues"][0]["id"] = "outside-the-approved-show"
        with self.assertRaisesRegex(index.IndexErrorDetail, "not an approved"):
            index.build_data(self.root, editorial)

    def test_long_sets_must_opt_in_to_a_bounded_target_and_recompute_the_clock(self):
        from scripts.prepare_41_sampler_review import rehearsal_clock
        data = index.build_data(self.root, self.editorial)
        self.assertNotIn("target_minutes", data["sampler"])
        rows = [dict(row, duration_ms=250_000, out_ms=row["in_ms"] + 250_000, caption_count=1)
                for row in data["stories"]]
        draft = self.editorial["sampler"]
        for bad in (True, 15.5, 181, 14, "30", None):
            with self.subTest(bad=bad), self.assertRaisesRegex(index.IndexErrorDetail, "whole-minute"):
                index.draft_sampler({"sampler": dict(draft, target_minutes=bad)}, rows)
        for sampler in (draft, dict(draft, target_minutes=16, duration_ms=600_001)):
            with self.assertRaisesRegex(index.IndexErrorDetail, "Select 10"):
                index.draft_sampler({"sampler": sampler}, rows)
        data["sampler"] = index.draft_sampler({"sampler": dict(draft, target_minutes=30)}, rows)
        data["show_duration_ms"] = rows[-1]["out_ms"]
        captions = [dict(narration_id=s["id"], start_ms=s["in_ms"], end_ms=s["out_ms"], text="Cue")
                    for s in rows]
        player, slices = rehearsal_clock(data, captions)
        self.assertEqual(len(slices), 4)
        self.assertEqual(player["duration_ms"], 1_003_000)
        self.assertEqual(player["captions"][-1]["end_ms"], player["duration_ms"])
        self.assertEqual(player["chapters"][1]["start_ms"], 251_000)

    def test_label_and_private_input_scope_are_checked_before_use(self):
        with self.assertRaisesRegex(index.IndexErrorDetail, "short, non-secret label"):
            index.prepare(self.root, self.editorial_path, "../outside", apply=True)
        with self.assertRaisesRegex(index.IndexErrorDetail, "private review JSON"):
            index.prepare(self.root, "config/themes.json", "bad-label", apply=True)
        self.assertFalse((self.root / index.OUTPUT_ROOT).exists())


if __name__ == "__main__":
    unittest.main()
