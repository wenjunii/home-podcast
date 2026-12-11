"""Preview or build the separate approved 3080 sampler using local inputs only."""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
import sys
import tempfile

from scripts.prepare_41_sampler_review import ROOT, json_bytes, new_file, output_target, private, require, show
from scripts.sampler_41_assets import TOE, assemble, check_review, gate_approval
from scripts.sampler_41_archive import write_native


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def source_ids(frame):
    return {layer.scene_id for layer in frame.prompt_layers}


def clock_audit(staging, manifest, plans):
    sequencer_path = staging / "sampler_sequencer.py"
    module = load_module("rh_sampler_clock_audit", sequencer_path)
    results = {}
    for name in plans:
        seq = module.PodcastSequencer.from_path(staging / f"{name}-visual-scenes.json")
        scenes, stories = seq.scenes, seq.stories
        entry = manifest["plans"][name]
        require(stories == manifest["stories"] and len(stories) == manifest["story_count"]
                and seq.duration_ms == manifest["duration_ms"] and seq.output_opacity_at(0) == 1.0
                and source_ids(seq.at(0)) == {scenes[0]["scene_id"]}, "The sampler must start cold with its first cue.")
        counts = {"scene_joins": 0, "story_joins": 0, "gaps": 0, "captions": 0}
        for previous, scene in zip(scenes, scenes[1:]):
            start = scene["start_ms"]
            before, after = seq.at(start - 1, crossfade_ms=3000), seq.at(start + 500, crossfade_ms=3000)
            require(source_ids(before) == {previous["scene_id"]}
                    and source_ids(after) == {previous["scene_id"], scene["scene_id"]}
                    and 0 < after.crossfade_progress < 1 and after.crossfade_ms > 0
                    and all(layer.weight > 0 for layer in after.prompt_layers)
                    and seq.neutral_mix_at(start + 500) == 0,
                    "An image starts early or a scene/story transition is not interpolated.")
            key = "story_joins" if previous["narration_id"] != scene["narration_id"] else "scene_joins"
            counts[key] += 1
        for story in stories[:-1]:
            middle = story["content_end_ms"] + 500
            frame = seq.at(middle, crossfade_ms=3000)
            last = next(scene for scene in reversed(scenes) if scene["narration_id"] == story["narration_id"])
            require(frame.caption_id is None and source_ids(frame) == {last["scene_id"]}
                    and seq.neutral_mix_at(middle) == 0 and seq.in_story_gap(middle),
                    "The outgoing image or empty caption does not hold across the gap.")
            counts["gaps"] += 1
        for cue in seq.captions:
            frame = seq.at(cue["start_ms"], crossfade_ms=3000)
            require(frame.caption_id == cue["caption_id"] and frame.caption_text == cue["text"],
                    "A caption is not delivered at its rebased speech time.")
            counts["captions"] += 1
        tail = seq.at(seq.duration_ms - 1, crossfade_ms=3000)
        require(source_ids(tail) == {scenes[-1]["scene_id"]} and seq.neutral_mix_at(tail.playhead_ms) == 0,
                "The new loop previews its next cue too early.")
        seq.loop_carry_enabled = True
        returned = seq.at(450, crossfade_ms=3000)
        require(source_ids(returned) == {scenes[-1]["scene_id"], scenes[0]["scene_id"]}
                and 0 < returned.crossfade_progress < 1
                and seq.navigate(stories[-1]["start_ms"], 1, loop=True) == 0
                and seq.navigate(stories[-1]["start_ms"], 1, loop=False) == stories[-1]["start_ms"]
                and seq.navigate(0, -1, loop=True) == stories[-1]["start_ms"], "Loop wrap or navigation is wrong.")
        seq.loop_enabled = False
        require(source_ids(seq.at(450, crossfade_ms=3000)) == {scenes[0]["scene_id"]},
                "A held timeline still interpolates from the old loop.")
        seq.story_crossfade_override_ms = 0
        require(seq.at(stories[1]["start_ms"] + 500, crossfade_ms=3000).crossfade_ms == 0,
                "The story and loop fade control does not follow its override.")
        seq.story_crossfade_override_ms = 15_000
        first_join = seq.at(stories[1]["start_ms"] + 100)
        first_scene = next(s for s in scenes if s["start_ms"] == stories[1]["start_ms"])
        require(first_join.crossfade_ms == min(15_000, first_scene["duration_ms"] // 2),
                "Long interpolation does not respect the scene-duration safety cap.")
        require(counts == {"scene_joins": entry["scenes"] - len(stories), "story_joins": len(stories) - 1,
                           "gaps": len(stories) - 1, "captions": entry["captions"]},
                "The full scene, story or caption inventory was not exercised.")
        results[name] = {**counts, "loop_join": True, "navigation_and_fade_controls": True}
        print(f"Verified {name} runtime sequence and its joins.", flush=True)
    return results


GUIDE = """# What We Carry Home — private TouchDesigner sampler

On the 3080, open **what-we-carry-home-s01.toe** in **TouchDesigner 2025.32820**.
Keep this folder in its current location with the three WAVs, three scene
plans and the sampler sequencer. This is a separate project from podcast.41.toe.
Close the other show first and leave both model servers stopped for the first
playback check.

The project opens paused at story 1 with **Balanced** visuals and
**Narration + Ambient** selected. In Show Control, use **Play**, the
{story_count}-story **Jump to Story** menu, or **Previous Story** / **Next Story**.
The three audio and three visual options are the same as in .41. Captions
follow the {duration} sampler clock; the VTT and SRT are included.

The {gaps} one-second silences match the listened rehearsal. They retain
the outgoing image until the next opening begins; the story and loop fades
use the existing post-onset interpolation controls. No extra silence is
added after the last story. Try the last-to-first wrap with **Loop Playlist**
on, or turn it off to hold at the end. Use only your selected renderer
for the later visual rehearsal; never start both.

The native file was built and re-expanded offline with TouchDesigner
2025.32820 tools. Audio PCM, inherited prompt text, relative scene timing,
caption timing, hold intervals, and CPU sequencer joins were verified.
This is ready for a live visual rehearsal, not a claim of a live renderer
review or an update to the full show or the 5090.
"""


def prepare(root, editorial, review_label, label, *, approved_review_sha=None, apply=False):
    root = Path(root).resolve()
    target = output_target(root, label)
    verified = check_review(root, editorial, review_label)
    _, _, receipt, _, _, cue_sha, receipt_sha = verified
    approval = gate_approval(receipt_sha, approved_review_sha, apply=apply)
    folder = target.relative_to(root).as_posix()
    summary = {
        "project": folder + "/" + TOE, "source_project": ".41", "profile": "3080_safe",
        "stories": receipt["stories"], "duration_ms": receipt["duration_ms"],
        "review_receipt_sha256": receipt_sha, "draft_cue_sheet_sha256": cue_sha,
        "exact_listening_receipt_supplied": approval, "live_visual_review": "pending",
        "media_generation_calls": 0, "paid_calls": 0, "network_calls": 0, "github_writes": 0,
        "changes_5090": 0, "apply": apply,
    }
    if not apply:
        return {**summary, "local_files_written": 0}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="build-td-sampler-") as temp:
        staging = Path(temp) / "edition"
        staging.mkdir()
        manifest, plans, audio = assemble(root, staging, folder, verified)
        for plan in plans.values():
            show.asset(root, plan["controller_module"], "approved .41 controller")
        new_file(staging / "sampler_sequencer.py", (ROOT / "touchdesigner/sampler_41_sequencer.py").read_bytes())
        tests = clock_audit(staging, manifest, plans)
        native = write_native(root, staging, target, manifest)
        report = {
            **summary, "one_second_story_gaps": manifest["story_count"] - 1, "trailing_audio_gap_ms": 0,
            "audio": audio, "scenes_per_path": manifest["plans"]["balanced"]["scenes"],
            "captions": manifest["plans"]["balanced"]["captions"],
            "playlist_sha256": private.sha(staging / "playlist.json"),
            "sequencer_sha256": private.sha(staging / "sampler_sequencer.py"),
            "native": native, "runtime_clock_audit": tests, "native_source_projects_unchanged": True,
        }
        guide = GUIDE.format(story_count=manifest["story_count"], gaps=report["one_second_story_gaps"],
                             duration=show.timestamp(manifest["duration_ms"], "."))
        new_file(staging / "START-HERE.md", guide.encode("utf-8"))
        new_file(staging / "verification.json", json_bytes(report))
        require(not target.exists(), "A sampler folder already exists; did not overwrite it.")
        staging.rename(target)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Original approved 3080 .41 checkout")
    parser.add_argument("--editorial", required=True, type=Path, help="Private story index and sampler cue JSON")
    parser.add_argument("--review-label", required=True, help="Existing private listening rehearsal folder label")
    parser.add_argument("--label", required=True, help="Fresh native sampler folder label")
    parser.add_argument("--approved-review-sha256", help="Exact rehearsal checksum after real user listening approval")
    parser.add_argument("--apply", action="store_true", help="Build in a new folder; default preview never writes")
    args = parser.parse_args(argv)
    try:
        result = prepare(args.root, args.editorial, args.review_label, args.label,
                         approved_review_sha=args.approved_review_sha256, apply=args.apply)
        print(json_bytes(result).decode("utf-8"), end="")
    except (show.CheckError, index.IndexErrorDetail, private.HandoffError) as error:
        print(f"Native sampler not exported: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError, wave.Error, EOFError, subprocess.SubprocessError):
        print("Native sampler not exported: invalid or unavailable local data (contents suppressed).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
