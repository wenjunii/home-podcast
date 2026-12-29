"""Build a private, offline listening library over the approved .41 files."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import quote
import wave

from home_podcast import private_handoff as private
from scripts import build_41_story_index as index
from scripts import prepare_41_sampler_review as review
from scripts import verify_3080_show_41 as show
from scripts.story_library_41_client import CLIENT
from scripts.story_library_41_page import PAGE

ROOT = Path(__file__).resolve().parents[1]
LEGACY_FORMAT = "recovered-homes-41-story-library-v1"
LEGACY_SHELL_SHA = "58dfc95a203812dbdec19f6dc8470be112d42ffb0318cb050f659add5eb47c56"
FORMAT = "recovered-homes-41-story-library-v2"
BARS = 176
require = show.require


def waveform(audio, start_ms, duration_ms):
    """Display-only RMS estimates. Sample both channels across each time bin."""
    frames = duration_ms * review.SAMPLES_PER_MS
    audio.setpos(start_ms * review.SAMPLES_PER_MS)
    levels = []
    for i in range(BARS):
        n = (i + 1) * frames // BARS - i * frames // BARS
        block = audio.readframes(n)
        require(len(block) == n * review.FRAME_BYTES and n > 0, "Short waveform read.")
        samples = memoryview(block).cast("h")
        # An odd stride alternates between L and R.
        part = samples[::(len(samples) // 256) | 1]
        levels.append(math.sqrt(sum(v * v for v in part) / len(part)))
    scale = max(1, max(levels))
    return [round(100 * math.sqrt(level / scale)) for level in levels]


def story_cues(data, plans):
    """Convert absolute show cues to story-relative times; retain actual end gates."""
    reference = plans["balanced"]
    captions, scenes = defaultdict(list), defaultdict(list)
    for mode in show.VISUAL_PATHS:
        show.same_visual_clock(reference, plans[mode], mode)
    for cue in reference["captions"]:
        captions[cue["narration_id"]].append(cue)
    for i, scene in enumerate(reference["scenes"]):
        prompts = {}
        for mode in show.VISUAL_PATHS:
            chunks = plans[mode]["scenes"][i]["prompt"]["chunks"]
            require(chunks and all(isinstance(c["text"], str) and c["text"].strip() for c in chunks),
                    "Missing visual prompt text.")
            prompts[mode] = "\n\n".join(c["text"] for c in chunks)
        scenes[scene["narration_id"]].append((scene, prompts))

    stories = []
    for row in data["stories"]:
        key, start, end = row["id"], row["in_ms"], row["out_ms"]
        require(len(captions[key]) == row["caption_count"] and len(scenes[key]) == row["scenes_per_visual_path"]
                and scenes[key] and scenes[key][0][0]["start_ms"] == start, "Missing story cues.")

        def times(cue):
            require(start <= cue["start_ms"] < cue["end_ms"] <= end, "A cue leaves its recording.")
            return {"start": cue["start_ms"] - start, "end": cue["end_ms"] - start}

        stories.append({
            **{k: row[k] for k in ("id", "number", "title", "places", "theme_slugs", "in_ms", "duration_ms",
                                    "source_story_id", "source_job_digest", "adaptation_digest")},
            "captions": [{**times(c), "text": c["text"]} for c in captions[key]],
            "scenes": [{**times(s), "prompts": p} for s, p in scenes[key]],
            **({"performance": row["performance"]} if "performance" in row else {}),
            "waves": {},
        })
    return stories


def render_page(model, shell=None):
    # Insert data last. Even a literal closing script tag must stay inert.
    payload = json.dumps(model, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    template = PAGE.replace("@@CLIENT@@", CLIENT) if shell is None else shell
    return template.replace("@@LIBRARY@@", payload).encode("utf-8")


def legacy_shell(page):
    """Verify the frozen v1 code separately; rebuild its embedded data from approved assets."""
    require(page.stat().st_size <= 8 * 1024 * 1024, "Unexpected legacy library size.")
    head, tag, rest = page.read_bytes().partition(b'id="library-data">')
    _, end, tail = rest.partition(b"</script>")
    shell = head + tag + b"@@LIBRARY@@" + end + tail
    require(private.digest_bytes(shell) == LEGACY_SHELL_SHA, "Unrecognized legacy library page.")
    return shell.decode("utf-8")


def existing_library(root, label):
    """Only examine an existing export under the private audience directory."""
    require(isinstance(label, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", label),
            "Invalid library label.")
    directory = f"{review.AUDIENCE}/{label}"
    page = show.asset(root, f"{directory}/index.html", "library page")
    receipt = show.asset(root, f"{directory}/verification.json", "library receipt")
    return page, receipt


def build(root, editorial, label, *, apply=False, verify=False):
    require(not (apply and verify), "Cannot write and verify an existing library in one operation.")
    root = Path(root).absolute()
    legacy = False
    if verify:
        saved_page, saved_receipt = existing_library(root, label)
        require(saved_receipt.stat().st_size < 65536, "Unexpected library receipt size.")
        legacy = index.json_object(saved_receipt).get("format") == LEGACY_FORMAT
        target = saved_page.parent
    else:
        target = review.output_target(root, label)
    data = index.build_data(root, index.read_editorial(root, editorial), performance=not legacy)
    plans = {mode: show.pinned_json(root, spec["path"], spec["sha256"], mode)
             for mode, spec in data["visual_plans"].items()}
    stories = story_cues(data, plans)
    paths = {mode: show.asset(root, data["audio"][mode], mode) for mode in show.AUDIO_MODES}
    info = {
        "format": LEGACY_FORMAT if legacy else FORMAT, "playlist_sha256": show.PLAYLIST_SHA, "stories": len(stories),
        "distinct_sources": len({s["source_story_id"] for s in stories}),
        "stories_with_places": sum(bool(s["places"]) for s in stories),
        "themes": len({t for s in stories for t in s["theme_slugs"]}),
        "captions": sum(len(s["captions"]) for s in stories),
        "scenes_per_path": sum(len(s["scenes"]) for s in stories),
        "visual_paths": len(plans), "audio_modes": len(paths), "show_ms": data["show_duration_ms"],
        "page": (target / "index.html").relative_to(root).as_posix(),
        "audio_copies": 0, "native_changes": 0, "network_calls": 0, "generation_calls": 0,
    }
    if not (apply or verify):
        return {**info, "local_files_written": 0, "wav_rehashed": False}

    stamps = {p: review.stamp(p) for p in paths.values()}
    show.verify(root)
    tracks = {}
    for mode, path in paths.items():
        tracks[mode] = quote(Path(os.path.relpath(path, target)).as_posix())
        with wave.open(str(path), "rb") as audio:
            for story in stories:
                story["waves"][mode] = waveform(audio, story["in_ms"], story["duration_ms"])
    require(all(review.stamp(p) == before for p, before in stamps.items()), "Audio changed during indexing.")
    model = {
        "format": index.FORMAT, "playlist_sha256": show.PLAYLIST_SHA, "themes": index.THEME_LABELS,
        "stories": stories, "tracks": tracks, "duration": data["show_duration_ms"],
        "gap": show.GAP_MS, "minimum": index.MIN_SET_MS, "maximum": index.MAX_SET_MS,
    }
    if not legacy:
        model["maxMinutes"] = index.MAX_CURATED_MINUTES
    page = render_page(model, legacy_shell(saved_page) if legacy else None)
    receipt = {**info, "page_sha256": private.digest_bytes(page), "page_bytes": len(page),
               "audio_sha256": data["audio_sha256"], "wav_rehashed": True, "local_files_written": 2}
    if verify:
        # Reconstruct both hashes independently; a modified page and a matching
        # modified receipt must not validate each other.
        for path, expected, kind in ((saved_page, page, "page"),
                                     (saved_receipt, review.json_bytes(receipt), "receipt")):
            require(path.stat().st_size == len(expected) and private.sha(path) == private.digest_bytes(expected),
                    f"Library {kind} differs from the current approved inputs or builder.")
        return {**receipt, "local_files_written": 0, "verified": True}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="library-build-", dir=target.parent) as temp:
        staging = Path(temp) / "library"
        staging.mkdir()
        review.new_file(staging / "index.html", page)
        review.new_file(staging / "verification.json", review.json_bytes(receipt))
        require(not target.exists(), "Library destination already exists.")
        staging.rename(target)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--editorial", type=Path, required=True, help="Private story index and sampler JSON")
    parser.add_argument("--label", required=True, help="Private library folder label")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Write HTML and receipt; default checks metadata only")
    mode.add_argument("--verify", action="store_true", help="Recheck existing HTML, receipt and WAVs without writing")
    args = parser.parse_args(argv)
    try:
        result = build(args.root, args.editorial, args.label, apply=args.apply, verify=args.verify)
        print(json.dumps(result, indent=2))
    except (show.CheckError, index.IndexErrorDetail, private.HandoffError) as error:
        print(f"Library check failed: {error}", file=sys.stderr)
        return 2
    except (OSError, KeyError, ValueError, TypeError, AttributeError, IndexError, EOFError, wave.Error):
        print("Library check failed: invalid or unavailable inputs (contents suppressed).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
