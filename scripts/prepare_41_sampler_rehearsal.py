"""Build the 3080 transition rehearsal as a separate paused native sampler copy."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from scripts import sampler_41_archive as archive
from scripts.prepare_41_sampler_native import clock_audit
from scripts.prepare_41_sampler_review import AUDIENCE, ROOT, json_bytes, new_file, output_target, private, require, show
from scripts.sampler_41_assets import FORTY_SHA, TOE, WAVS

REHEARSAL_TOE = "what-we-carry-home-r01.toe"
LEGACY_RECEIPT = "24a21651c2a4325b55c9ecae15626e397695d39b0612c7e82b544e36c6c3c455"
LEGACY_SEQUENCER = "b674e2afb28db1613469763aa8c535b15225e5807679f8582df986b8942bcb07"
CALLBACKS = archive.CONTROL + "/playlist_callbacks.text"
EXECUTE = archive.PREFIX + "/execute_callbacks"
PRE_ROLL_MS = 4000
POST_ROLL_MS = 4000


def bookmarks_for(manifest, scenes):
    stories = manifest["stories"]
    require(len(stories) >= 2 and stories[0]["gap_after_ms"] == 1000
            and stories[-1]["gap_after_ms"] == 0, "The approved story gap and loop clock are required.")
    inside = next((scene for previous, scene in zip(scenes, scenes[1:])
                   if previous["narration_id"] == scene["narration_id"]
                   and previous["end_ms"] == scene["start_ms"]), None)
    if inside is None:
        inside = next((scene for scene in scenes if scene["role"] != "story_opening"), None)
    require(inside is not None, "This sampler has no within-story scene join to rehearse.")
    story_by_id = {story["narration_id"]: story for story in stories}
    story = story_by_id[inside["narration_id"]]
    duration = manifest["duration_ms"]
    scene_start, next_story = inside["start_ms"], stories[1]["start_ms"]
    return {
        "rehearsal_scene": {"label": f"Rehearsal: scene change (story {story['number']})",
            "seek_ms": max(story["start_ms"], scene_start - PRE_ROLL_MS), "join_ms": scene_start,
            "after_ms": min(POST_ROLL_MS, inside["duration_ms"]), "wrap": False},
        "rehearsal_gap": {"label": "Rehearsal: 1-second story gap (1 to 2)",
            "seek_ms": max(0, next_story - PRE_ROLL_MS), "join_ms": next_story,
            "after_ms": POST_ROLL_MS, "gap_ms": 1000, "wrap": False},
        "rehearsal_loop": {"label": f"Rehearsal: playlist loop ({len(stories)} to 1)",
            "seek_ms": max(stories[-1]["start_ms"], duration - PRE_ROLL_MS), "join_ms": duration,
            "after_ms": POST_ROLL_MS, "wrap": True},
    }


def source_sampler(root, label):
    require(isinstance(label, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", label)
            and not private.SECRET.search(label.encode()), "Use the existing private native sampler label.")
    rel = f"{AUDIENCE}/{label}"
    verified = {}

    def pin(name, expected, detail):
        path = show.asset(root, name, detail)
        digest = private.sha(path)
        require(expected is None or digest == expected, f"{detail} differs from the approved sampler.")
        verified[path] = digest
        return path

    report = pin(rel + "/verification.json", None, "native sampler receipt")
    receipt = json.loads(report.read_bytes())
    native = receipt["native"]
    legacy = verified[report] == LEGACY_RECEIPT
    require((legacy or (receipt.get("exact_listening_receipt_supplied") is True and receipt.get("apply") is True))
            and native["new_toe"] == TOE and native["touchdesigner_build"] == show.BUILD
            and native["saved_paused"] is True and native["live_variations"] is False,
            "Use a built, listening-approved 3080 sampler, not an unreviewed cue sheet.")
    playlist = pin(rel + "/playlist.json", receipt["playlist_sha256"], "sampler playlist")
    manifest = json.loads(playlist.read_bytes())
    stories, duration = manifest["stories"], manifest["duration_ms"]
    require(manifest["profile"] == "3080_safe" and manifest["target_toe"] == TOE
            and manifest["source_manifest_sha256"] == show.PLAYLIST_SHA
            and (manifest["listening_approval"] == receipt["listening_approval"] if legacy else
                 manifest["approved_listening_receipt_sha256"] == receipt["review_receipt_sha256"])
            and manifest["story_count"] == len(stories) == receipt["stories"]
            and duration == receipt["duration_ms"] and manifest["silent_gap_after_last_ms"] == 0
            and manifest["gap_colour_enabled"] is False and native["fps"] == 60
            and native["timeline_end_frame"] == (duration * 60 + 999) // 1000 + 1
            and manifest["executable"] is True and len(stories) >= 2,
            "Sampler playback and approval clocks do not match.")
    toe = pin(rel + "/" + TOE, native["sha256"], "approved sampler TOE")
    pin(private.TOE_41, show.TOE_SHA, "approved .41 TOE")
    pin("podcast.40.toe", FORTY_SHA, "preserved .40 TOE")
    sequencer_sha = LEGACY_SEQUENCER if legacy else receipt["sequencer_sha256"]
    pin(rel + "/sampler_sequencer.py", sequencer_sha, "approved sampler sequencer")
    for mode, name in WAVS.items():
        digest = manifest["audio_sha256"][mode]
        require(manifest["audio"][mode] == f"{rel}/{name}"
                and receipt["audio"][mode]["sha256"] == digest
                and receipt["audio"][mode]["frames"] == duration * 48, "A sampler audio route is not approved.")
        pin(manifest["audio"][mode], digest, mode + " WAV")
    plans = {}
    by_id = {row["narration_id"]: row for row in stories}
    for mode in show.VISUAL_PATHS:
        entry = manifest["plans"][mode]
        require(entry["path"] == f"{rel}/{mode}-visual-scenes.json", "A sampler visual route is not local.")
        plan = json.loads(pin(entry["path"], entry["sha256"], mode + " plan").read_bytes())
        require(plan["sequencer_module"] == rel + "/sampler_sequencer.py", "The playhead uses a different sequencer.")
        show.verify_visual_path(plan, mode, manifest, by_id)
        if plans:
            show.same_visual_clock(plans["original"], plan, mode)
        plans[mode] = plan
    for kind in ("srt", "vtt"):
        caption = pin(f"{rel}/captions.{kind}", None, "approved sampler captions")
        show.verify_caption_export(caption, kind, plans["original"]["captions"])
    return toe, playlist, manifest, plans, verified


MENU_CALLBACKS = '''
_normal_value_change = onValueChange
_normal_pulse = onPulse


def onValueChange(par, prev):
    if par.name == "Storychoice":
        choice = str(par.eval())
        if choice in _REHEARSAL_BOOKMARKS:
            arm_rehearsal(choice)
            return
        cancel_rehearsal(_rig()[0])
    _normal_value_change(par, prev)


def onPulse(par):
    if par.name in ("Nextstory", "Previousstory", "Restartplaylist"):
        cancel_rehearsal(_rig()[0])
    _normal_pulse(par)
'''


def rehearsal_callbacks(code, runtime, bookmarks):
    require(code.count(f'"{TOE}"') == 1 and "_REHEARSAL_BOOKMARKS" not in code
            and "def onValueChange(" in code and "def onPulse(" in code,
            "Source sampler has an unexpected playlist callback attachment.")
    result = (code.replace(f'"{TOE}"', f'"{REHEARSAL_TOE}"') + "\n" + runtime
              + f"\n_REHEARSAL_BOOKMARKS = {bookmarks!r}\n" + MENU_CALLBACKS)
    compile(result, "sampler_rehearsal_callbacks", "exec")
    return result


def build_copy(source, staging, target, manifest, bookmarks, runtime):
    with tempfile.TemporaryDirectory(prefix="rh-") as folder:
        scratch = Path(folder).resolve()
        toe, collapsed, check = [scratch / f"{name}.toe" for name in ("s", "n", "r")]
        shutil.copy2(source, toe)
        tree, toc, paths = archive.expand(toe)
        before = {name: private.sha(path) for name, path in paths.items()}
        changed = set()

        def save(name, data):
            blob = data.encode("utf-8") if isinstance(data, str) else data
            require(not archive.protected(name) and not private.SECRET.search(blob),
                    "Unexpected protected native edit or credential-shaped content.")
            paths[name].write_bytes(blob)
            changed.add(name)

        def read(name):
            return paths[name].read_text(encoding="utf-8")

        name = archive.PREFIX + ".parm"
        bindings = {"Playlistmanifest": target / "playlist.json"}
        bindings.update({param: target / "runtime" / filename for param, filename in (
            ("Livecontroljson", "control.json"), ("Livestatusjson", "status.json"), ("Livecurrentjson", "current.json"))})
        text = read(name)
        for param, value in bindings.items():
            text = archive.par(text, param, archive.td_literal(value))
        save(name, text)

        name = archive.CONTROL + ".cparm"
        choices = archive.story_choices(manifest["stories"]) + [(key, b["label"]) for key, b in bookmarks.items()]
        save(name, archive.replace_story_menu(read(name), manifest["story_count"], choices))

        original = paths[CALLBACKS].read_bytes()
        code = rehearsal_callbacks(archive.decode_dat(original), runtime, bookmarks)
        save(CALLBACKS, archive.encode_dat(original, code))

        name = EXECUTE + ".text"
        original = paths[name].read_bytes()
        code = archive.decode_dat(original)
        inert = "def onFrameEnd(frame):\n    return\n"
        require(code.count(inert) == 1, "The sampler frame-end callback is already occupied.")
        code = code.replace(inert, 'def onFrameEnd(frame):\n    owner = parent()\n'
                            '    owner.op("show_control/playlist_callbacks").module.sample_rehearsal(owner)\n')
        compile(code, "sampler_rehearsal_frame_end", "exec")
        save(name, archive.encode_dat(original, code))
        name = EXECUTE + ".parm"
        contents = read(name)
        require("framestart 0 on\n" in contents and "frameend " not in contents,
                "Expected a separate passive frame-end observation point.")
        save(name, contents.replace("framestart 0 on\n", "framestart 0 on\nframeend 0 on\n"))

        name = "local/set_variables.table"
        names = paths[name].read_bytes()
        require(len(TOE) == len(REHEARSAL_TOE) and names.count(TOE.encode()) == names.count(b"TOENAME") == 1,
                "Unexpected source sampler name table.")
        save(name, names.replace(TOE.encode(), REHEARSAL_TOE.encode()))

        require(len(changed) == 6 and all(private.sha(paths[name]) == digest
                                         for name, digest in before.items() if name not in changed),
                "Rehearsal changed an unrelated native archive member.")
        for name in ("StreamDiffusionTD", "StreamDiffusionTD2"):
            out = archive.PREFIX + f"/{name}/out1.n"
            require(out in paths and paths[out].read_bytes().startswith(b"TOP:out\n"),
                    "A renderer's passive output TOP is missing from the saved rig.")
        members = archive.roundtrip(tree, toc, paths, collapsed, check, staging / REHEARSAL_TOE)
    return {"sha256": private.sha(staging / REHEARSAL_TOE), "archive_entries_roundtripped": members,
            "native_rehearsal_members": sorted(changed), "unchanged_archive_entries": members - len(changed),
            "saved_paused": True, "renderer_audio_spout_members_unchanged": True}


GUIDE = """# Transition rehearsal — RTX 3080 only

Open **{toe}** in **TouchDesigner 2025.32820** after closing the other show.
This opens paused and reads the approved sampler's audio and visuals in place.
Leave the source sampler folder where it is. The `.40`, `.41`, and approved
sampler projects are separate and are not modified by this copy.

1. Open **Show Control → Playlist → Jump to Story**. Below the normal story
   list are three **Rehearsal** choices: a scene change, the one-second
   story gap, and the final story → first story loop.
2. Select one to cue it while paused. Press **Play** to watch roughly four
   seconds on either side of the join. The copy pauses after the excerpt.
   The loop bookmark enables **Loop Playlist**. To re-arm the same excerpt,
   briefly choose another menu item, then select that bookmark again.
3. Open the `status_out` Table DAT under `/project1/podcast_visualizer`.
   Check `rehearsal_locked_audio_ms` and `rehearsal_cue_offset_ms` against
   `scene_id`, `prompt_layers`, `crossfade_progress` and the two output rows.
   This is the WAV's timeline clock, not a measurement of speaker latency.
4. First rehearse with both renderers stopped. To check the actual images,
   start **only your chosen** StreamDiffusionTD server, wait until its preview
   is ready, then replay the bookmarks. Check for no early incoming image,
   an outgoing-image hold during the gap, and interpolation into the first
   cue after the loop. An output TOP cook is passive timing evidence only:
   it may be a repeated buffer and is not proof of correspondence to a prompt.

The offline receipt verifies the saved profiles, source asset hashes, cue
clock, and native archive roundtrip. The in-app visual review is still pending.
"""


def prepare(root, native_label, label, *, apply=False):
    root = Path(root).resolve()
    target = output_target(root, label)
    source, playlist, manifest, plans, pinned = source_sampler(root, native_label)
    bookmarks = bookmarks_for(manifest, plans["balanced"]["scenes"])
    report = {"project": (target / REHEARSAL_TOE).relative_to(root).as_posix(),
              "source": source.relative_to(root).as_posix(), "source_sha256": pinned[source],
              "source_playlist_sha256": pinned[playlist], "profile": "3080_safe",
              "stories": manifest["story_count"], "duration_ms": manifest["duration_ms"],
              "bookmarks": bookmarks, "live_visual_review": "pending", "models_started": 0,
              "media_generation_calls": 0, "network_calls": 0, "changes_5090": 0, "apply": apply}
    if not apply:
        return {**report, "local_files_written": 0}
    report["runtime_clock_audit"] = clock_audit(source.parent, manifest, plans)
    runtime = (ROOT / "touchdesigner/sampler_41_rehearsal.py").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="build-rehearsal-", dir=target.parent) as temp:
        staging = Path(temp) / "edition"
        staging.mkdir()
        (staging / "runtime").mkdir()
        new_file(staging / "playlist.json", playlist.read_bytes())
        report["native"] = build_copy(source, staging, target, manifest, bookmarks, runtime)
        require(all(private.sha(path) == digest for path, digest in pinned.items())
                and private.sha(staging / "playlist.json") == pinned[playlist],
                "A protected source changed during the rehearsal build.")
        new_file(staging / "START-HERE.md", GUIDE.format(toe=REHEARSAL_TOE).encode("utf-8"))
        report["protected_inputs_unchanged"] = True
        report["local_files_written"] = 4
        new_file(staging / "verification.json", json_bytes(report))
        require(not target.exists(), "A rehearsal folder already exists; did not overwrite it.")
        staging.rename(target)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--native-label", required=True, help="Existing approved native sampler folder label")
    parser.add_argument("--label", required=True, help="Fresh private rehearsal folder label")
    parser.add_argument("--apply", action="store_true", help="Write the new test copy; default is read-only")
    args = parser.parse_args(argv)
    try:
        report = prepare(args.root, args.native_label, args.label, apply=args.apply)
    except show.CheckError as error:
        print(f"Sampler rehearsal blocked: {error}", file=sys.stderr)
        return 2
    except (OSError, SyntaxError, ValueError, KeyError, IndexError, TypeError) as error:
        print(f"Sampler rehearsal blocked: {type(error).__name__} (contents suppressed).", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
