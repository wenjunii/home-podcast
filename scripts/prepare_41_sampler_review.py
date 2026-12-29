"""Preview or build a private listening rehearsal from approved .41 audio."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import wave

from home_podcast import private_handoff as private
from scripts import build_41_story_index as index
from scripts import verify_3080_show_41 as show
from scripts.sampler_41_player import TEMPLATE

ROOT = Path(__file__).resolve().parents[1]

PRIVATE_WORK = "work/storytelling-real-december"
AUDIENCE = PRIVATE_WORK + "/audience-index"
REVIEW_FORMAT = "recovered-homes-41-sampler-rehearsal-v1"
BIN = PRIVATE_WORK + "/tools/ffmpeg-9.0.2/ffmpeg-9.0.2-essentials_build/bin"
TRACKS = {
    "combined": {"file": "mix.flac", "label": "Full mix"},
    "voices_only": {"file": "narration.flac", "label": "Narration"},
    "soundscape_only": {"file": "ambience.flac", "label": "Ambience"},
}
SAMPLES_PER_MS = 48
FRAME_BYTES = 4
FRAMES_PER_READ = 262_144
PROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
require = show.require


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def new_file(path, data):
    require(not private.SECRET.search(data), "Credential-shaped content in review text; contents suppressed.")
    with path.open("xb") as output:
        output.write(data)


def rehearsal_clock(data, captions):
    sampler = data["sampler"]
    require(sampler["status"] == "awaiting cue-sheet review"
            and 2 <= len(sampler["cues"]) <= show.STORIES
            and index.MIN_SET_MS <= sampler["duration_ms"] <= index.set_limit_ms(sampler)
            and sampler["gap_between_ms"] == show.GAP_MS and sampler["trailing_gap_ms"] == 0,
            "The saved draft and its gap policy are required.")
    caption_groups = {}
    for cue in captions:
        caption_groups.setdefault(cue["narration_id"], []).append(cue)

    chapters, slices, rebased = [], [], []
    elapsed = 0
    for number, row in enumerate(sampler["cues"], 1):
        start, end = row["in_ms"], row["out_ms"]
        start_set, end_set = row["set_in_ms"], row["set_out_ms"]
        require(number == row["cue"] and 0 <= start < end <= data["show_duration_ms"]
                and start_set == elapsed and end - start == end_set - start_set == row["duration_ms"],
                "A sampler row does not cover the complete source story at the expected time.")
        all_cues = caption_groups[row["id"]]
        require(len(all_cues) == row["caption_count"], "Missing approved captions for a sampler story.")
        for cue in all_cues:
            begin, finish = cue["start_ms"], cue["end_ms"]
            require(start <= begin < finish <= end, "A selected caption leaves its source narration.")
            rebased.append({
                "start_ms": start_set + begin - start, "end_ms": start_set + finish - start,
                "chapter": number, "text": cue["text"],
            })
        chapters.append({
            "number": number, "title": row["title"], "theme": row["theme"],
            "note": row["program_note"], "start_ms": start_set, "end_ms": end_set,
        })
        slices.append((start * SAMPLES_PER_MS, (end - start) * SAMPLES_PER_MS))
        elapsed = end_set + show.GAP_MS
    require(chapters[-1]["end_ms"] == sampler["duration_ms"]
            and all(a["end_ms"] <= b["start_ms"] for a, b in zip(rebased, rebased[1:])),
            "Sampler captions or final boundary are out of order.")
    return {
        "title": sampler["title"], "status": "Draft • listening review",
        "duration_ms": sampler["duration_ms"], "gap_ms": show.GAP_MS,
        "chapters": chapters, "captions": rebased, "tracks": TRACKS,
    }, slices


def caption_bytes(cues, kind):
    separator = "." if kind == "vtt" else ","
    blocks = []
    for number, cue in enumerate(cues, 1):
        start, end = [show.timestamp(cue[key], separator) for key in ("start_ms", "end_ms")]
        blocks.append(f"{number}\n{start} --> {end}\n{cue['text']}\n")
    return (("WEBVTT\n\n" if kind == "vtt" else "") + "\n".join(blocks)).encode("utf-8")


def stamp(path):
    state = path.stat()
    return (state.st_size, state.st_mtime_ns, state.st_ino)


def write_track(source, target, slices, ffmpeg, ffprobe, expected_frames):
    pcm = hashlib.sha256()
    transmitted = 0
    command = [str(ffmpeg), "-v", "error", "-nostdin", "-n", "-f", "s16le", "-ar", "48000",
               "-ac", "2", "-i", "pipe:0", "-map_metadata", "-1", "-c:a", "flac", str(target)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, creationflags=PROCESS_FLAGS) as encoder:
        def feed(block):
            nonlocal transmitted
            require(encoder.stdin.write(block) == len(block), "Incomplete audio write to the local encoder.")
            pcm.update(block)
            transmitted += len(block)

        with wave.open(str(source), "rb") as audio:
            for block in pcm_blocks(audio, slices):
                feed(block)
        encoder.stdin.close()
        require(encoder.wait() == 0, "Could not encode a local lossless review track.")
    require(transmitted == expected_frames * FRAME_BYTES, "The assembled track did not match the sampler clock.")

    probe = subprocess.run([str(ffprobe), "-v", "error", "-show_entries",
                            "stream=codec_name,sample_rate,channels,duration_ts,time_base",
                            "-of", "json", str(target)], check=True, capture_output=True,
                           stdin=subprocess.DEVNULL, creationflags=PROCESS_FLAGS)
    streams = json.loads(probe.stdout)["streams"]
    require(streams == [{
        "codec_name": "flac", "sample_rate": "48000", "channels": 2,
        "duration_ts": expected_frames, "time_base": "1/48000",
    }], "Lossless track format or clock differs.")
    observed = hashlib.sha256()
    observed_bytes = 0
    command = [str(ffmpeg), "-v", "error", "-nostdin", "-i", str(target),
               "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=PROCESS_FLAGS) as decoder:
        for block in iter(lambda: decoder.stdout.read(1024 * 1024), b""):
            observed.update(block)
            observed_bytes += len(block)
        require(decoder.wait() == 0, "Could not decode the assembled review track for verification.")
    require(observed_bytes == transmitted and observed.digest() == pcm.digest(),
            "Decoded review audio is not a sample-for-sample match to the approved story slices and silence.")
    return {"frames": expected_frames, "sha256": private.sha(target),
            "decoded_pcm_sha256": observed.hexdigest(), "lossless_pcm_match": True, "bytes": target.stat().st_size}


def output_target(root, label):
    require(isinstance(label, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", label)
            and not private.SECRET.search(label.encode()), "Choose a fresh, non-secret label.")
    target = private.checked_path(root, f"{AUDIENCE}/{label}")
    require(not target.exists(), "The destination already exists; choose a fresh label.")
    return target


def review_context(root, editorial):
    parent = show.pinned_json(root, private.PLAYLIST_41, show.PLAYLIST_SHA, "approved .41 playlist")
    data = index.build_data(root, index.read_editorial(root, editorial))
    entry = parent["plans"]["balanced"]
    plan = show.pinned_json(root, entry["path"], entry["sha256"], "approved caption clock")
    player, slices = rehearsal_clock(data, plan["captions"])
    return parent, data, player, slices


def render_page(player):
    inline = json.dumps(player, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    return TEMPLATE.replace("@@REVIEW_DATA@@", inline).encode("utf-8")


def pcm_blocks(wav, slices):
    """Yield complete story PCM in set order, with exact silent joins."""
    silence = bytes(show.GAP_MS * SAMPLES_PER_MS * FRAME_BYTES)
    for number, (offset, count) in enumerate(slices):
        if number:
            yield silence
        wav.setpos(offset)
        while count:
            request = min(count, FRAMES_PER_READ)
            block = wav.readframes(request)
            require(len(block) == request * FRAME_BYTES, "Unexpected short read from the approved WAV.")
            yield block
            count -= request


def prepare(root, editorial, label, *, apply=False):
    root = Path(root).resolve()
    target = output_target(root, label)
    parent, data, player, slices = review_context(root, editorial)
    cue_sha = private.digest_bytes(json_bytes(data))
    summary = {
        "review": (target / "index.html").relative_to(root).as_posix(),
        "format": REVIEW_FORMAT, "status": "draft_listening_review", "apply": apply,
        "playback_installation": False, "stories": len(slices), "duration_ms": player["duration_ms"],
        "approved_playlist_sha256": show.PLAYLIST_SHA, "draft_cue_sheet_sha256": cue_sha,
        "one_second_silent_gaps": len(slices) - 1, "trailing_gap_ms": 0,
        "captions": len(player["captions"]), "native_changes": 0, "network_calls": 0, "generation_calls": 0,
    }
    if not apply:
        return {**summary, "local_files_written": 0}
    native = show.asset(root, private.TOE_41, "approved .41 project")
    require(private.sha(native) == show.TOE_SHA, "The approved .41 project differs from its receipt.")
    sources = {mode: show.asset(root, data["audio"][mode], mode + " WAV") for mode in TRACKS}
    fixed = {path: stamp(path) for path in (native, *sources.values())}
    for mode, source in sources.items():
        show.verify_wave(source, mode, parent["stories"], parent["duration_ms"], data["audio_sha256"][mode])

    ffmpeg, ffprobe = [show.asset(root, BIN + "/" + name + ".exe", name) for name in ("ffmpeg", "ffprobe")]
    frames = player["duration_ms"] * SAMPLES_PER_MS
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sampler-rehearsal-build-", dir=target.parent) as tmp:
        staging = Path(tmp) / "review"
        staging.mkdir()
        audio = {}
        for mode, track in TRACKS.items():
            name = track["file"]
            audio[mode] = {"file": name, "approved_source_sha256": data["audio_sha256"][mode],
                           **write_track(sources[mode], staging / name, slices, ffmpeg, ffprobe, frames)}
        for kind in ("srt", "vtt"):
            path = staging / f"captions.{kind}"
            new_file(path, caption_bytes(player["captions"], kind))
            show.verify_caption_export(path, kind, player["captions"])
        new_file(staging / "index.html", render_page(player))
        require(all(stamp(path) == fingerprint for path, fingerprint in fixed.items()),
                "A verified .41 source changed during the build.")
        receipt = {
            **{key: val for key, val in summary.items() if key not in {"apply", "review"}},
            "caption_sha256": {kind: private.sha(staging / f"captions.{kind}") for kind in ("srt", "vtt")},
            "index_sha256": private.sha(staging / "index.html"), "audio": audio,
            "source_gains_and_timing_unchanged": True,
        }
        encoded = json_bytes(receipt)
        new_file(staging / "verification.json", encoded)
        require(not target.exists(), "That review folder already exists; nothing overwritten.")
        staging.rename(target)
    return {**summary, "review_receipt_sha256": private.digest_bytes(encoded), "local_files_written": 7}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Local approved .41 checkout")
    parser.add_argument("--editorial", type=Path, required=True, help="Private story index and sampler cue JSON")
    parser.add_argument("--label", required=True, help="Fresh private review folder label")
    parser.add_argument("--apply", action="store_true", help="Write a new review; default checks only")
    args = parser.parse_args(argv)
    try:
        print(json_bytes(prepare(args.root, args.editorial, args.label, apply=args.apply)).decode("utf-8"), end="")
    except (show.CheckError, index.IndexErrorDetail) as error:
        print(f"Review not exported: {error}", file=sys.stderr)
        return 2
    except (ValueError, OSError, KeyError, TypeError, EOFError, wave.Error, subprocess.SubprocessError):
        print("Review not exported: invalid or unavailable local data (contents suppressed).", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
