"""Retiming and sample-for-sample validation for the approved native sampler."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import wave

from scripts.prepare_41_sampler_review import (
    AUDIENCE, BIN, FRAME_BYTES, PROCESS_FLAGS, REVIEW_FORMAT, SAMPLES_PER_MS, TRACKS,
    json_bytes, new_file, pcm_blocks, private, rehearsal_clock, require, review_context, show,
)

TOE = "what-we-carry-home-s01.toe"
FORTY_SHA = "6b411b5386c368f734327820d8460a94521bb70beecd85569d7e52390763018b"
WAVS = {"voices_only": "narration-only.wav", "soundscape_only": "ambience-only.wav",
        "combined": "narration-and-ambience.wav"}


def check_review(root, editorial, review_label):
    require(isinstance(review_label, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", review_label)
            and not private.SECRET.search(review_label.encode()), "Use the saved private review label.")
    parent, data, player, slices = review_context(root, editorial)
    rehearsal = f"{AUDIENCE}/{review_label}"
    receipt_path = show.asset(root, rehearsal + "/verification.json", "listened rehearsal receipt")
    with receipt_path.open("rb") as stream:
        encoded = stream.read(512 * 1024 + 1)
    require(len(encoded) <= 512 * 1024 and not private.SECRET.search(encoded),
            "Invalid or credential-shaped rehearsal receipt; contents suppressed.")
    receipt = json.loads(encoded)
    cue_sha = private.digest_bytes(json_bytes(data))
    require(receipt.get("format") in (REVIEW_FORMAT, None)
            and receipt["status"] == "draft_listening_review" and not receipt["playback_installation"]
            and receipt["draft_cue_sheet_sha256"] == cue_sha
            and receipt["approved_playlist_sha256"] == show.PLAYLIST_SHA
            and receipt["duration_ms"] == player["duration_ms"]
            and receipt["stories"] == len(slices) == len(player["chapters"])
            and receipt["captions"] == len(player["captions"])
            and receipt["one_second_silent_gaps"] == len(slices) - 1 and receipt["trailing_gap_ms"] == 0,
            "Use the exact reviewed .41 rehearsal and matching cue sheet.")
    require(private.sha(show.asset(root, rehearsal + "/index.html", "listened player")) == receipt["index_sha256"]
            and set(receipt["audio"]) == set(TRACKS), "The listened player or its track list changed.")
    for kind, track in receipt["audio"].items():
        require(track["file"] == TRACKS[kind]["file"] and track["approved_source_sha256"] == data["audio_sha256"][kind]
                and track["lossless_pcm_match"] is True and track["frames"] == player["duration_ms"] * SAMPLES_PER_MS
                and re.fullmatch(r"[0-9a-f]{64}", track["decoded_pcm_sha256"]),
                "The rehearsal track does not match the approved .41 PCM receipt.")
        source = show.asset(root, rehearsal + "/" + track["file"], "listened FLAC")
        require(source.stat().st_size == track["bytes"] and private.sha(source) == track["sha256"],
                "A listened track changed after the rehearsal was saved.")
    for kind in ("srt", "vtt"):
        path = show.asset(root, rehearsal + "/captions." + kind, "listened caption export")
        require(private.sha(path) == receipt["caption_sha256"][kind], "A listened caption export changed.")
        show.verify_caption_export(path, kind, player["captions"])
    return parent, data, receipt, rehearsal, slices, cue_sha, private.digest_bytes(encoded)


def gate_approval(receipt_sha, supplied, *, apply):
    if supplied is None:
        require(not apply, "Native apply requires the exact rehearsal SHA after real listening approval.")
        return False
    require(re.fullmatch(r"[0-9a-fA-F]{64}", supplied) and supplied.lower() == receipt_sha,
            "The approved rehearsal SHA does not match the saved rehearsal.")
    return True

def edition_stories(parent, sampler):
    by_id = {row["narration_id"]: row for row in parent["stories"]}
    rows, elapsed = [], 0
    for number, cue in enumerate(sampler["cues"], 1):
        original = by_id[cue["id"]]
        require(cue["in_ms"] == original["start_ms"] and cue["out_ms"] == original["content_end_ms"]
                and cue["duration_ms"] == original["narration_duration_ms"]
                and cue["set_in_ms"] == elapsed
                and cue["set_out_ms"] - elapsed == cue["duration_ms"],
                "The sampler must use complete approved story ranges in the listened order.")
        gap = show.GAP_MS if number < len(sampler["cues"]) else 0
        end = cue["set_out_ms"] + gap
        rows.append({**original, "number": number, "start_ms": elapsed, "content_end_ms": cue["set_out_ms"],
                     "end_ms": end, "duration_ms": end - elapsed, "gap_after_ms": gap})
        elapsed = end
    require(len(rows) >= 2 and len({row["narration_id"] for row in rows}) == len(rows)
            and elapsed == sampler["duration_ms"],
            "The sampler duration or scope differs from the listening review.")
    return rows, by_id


def shift(row, delta, keys):
    for key in keys:
        if key not in row:
            continue
        require(type(row[key]) is int and row[key] + delta >= 0, "A timing field does not have a valid absolute clock.")
        row[key] += delta


def project_clock(plan, stories, by_id):
    scenes, captions = [], []
    for story in stories:
        key = story["narration_id"]
        parent = by_id[key]
        delta = story["start_ms"] - parent["start_ms"]
        for original in plan["scenes"]:
            if original["narration_id"] != key:
                continue
            scene = deepcopy(original)
            shift(scene, delta, ("start_ms", "end_ms", "semantic_latest_ms"))
            if "speech_anchor" in scene:
                shift(scene["speech_anchor"], delta, ("not_before_ms",))
            if "semantic_boundary" in scene:
                shift(scene["semantic_boundary"], delta, ("start_ms", "end_ms"))
            for gate in scene["material_gates"]:
                shift(gate, delta, ("start_ms", "end_ms", "not_before_ms"))
                require(gate["not_before_ms"] <= scene["start_ms"], "A visual reveal precedes its narrated evidence.")
            scene["sequence"] = len(scenes) + 1
            require(scene["prompt"] == original["prompt"] and scene["grounding"] == original["grounding"]
                    and scene["start_ms"] - story["start_ms"] == original["start_ms"] - parent["start_ms"]
                    and scene["end_ms"] - scene["start_ms"] == original["duration_ms"],
                    "A reviewed prompt, grounding record or story-relative interval changed.")
            scenes.append(scene)
        for original in plan["captions"]:
            if original["narration_id"] != key:
                continue
            cue = deepcopy(original)
            shift(cue, delta, ("start_ms", "end_ms", "speech_end_ms"))
            captions.append(cue)
    return scenes, captions


def decode_review_audio(root, staging, rehearsal, parent, data, receipt, slices, stories):
    ffmpeg = show.asset(root, BIN + "/ffmpeg.exe", "cached FFmpeg")
    frames = receipt["duration_ms"] * SAMPLES_PER_MS
    proof = {}
    for kind, name in WAVS.items():
        track = receipt["audio"][kind]
        original = show.asset(root, data["audio"][kind], "approved .41 WAV")
        show.verify_wave(original, kind, parent["stories"], parent["duration_ms"], data["audio_sha256"][kind])
        expected = hashlib.sha256()
        with wave.open(str(original), "rb") as wav:
            for block in pcm_blocks(wav, slices):
                expected.update(block)
        require(expected.hexdigest() == track["decoded_pcm_sha256"],
                "Listened track receipt does not match the pinned .41 source PCM.")
        source = show.asset(root, f"{rehearsal}/{track['file']}", f"listened {kind} FLAC")
        require(private.sha(source) == track["sha256"], "A listened rehearsal track changed.")
        target = staging / name
        subprocess.run([str(ffmpeg), "-v", "error", "-nostdin", "-n", "-i", str(source),
                        "-map", "0:a:0", "-map_metadata", "-1", "-c:a", "pcm_s16le", str(target)],
                       check=True, stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=60, creationflags=PROCESS_FLAGS)
        with wave.open(str(target), "rb") as wav:
            require((wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes())
                    == (48_000, 2, 2, frames), "The TD WAV format or exact runtime changed.")
            decoded = hashlib.sha256()
            for block in iter(lambda: wav.readframes(262_144), b""):
                decoded.update(block)
            require(decoded.digest() == expected.digest(),
                    "The TD track differs from the listened rehearsal and approved story PCM.")
            silence = bytes(show.GAP_MS * SAMPLES_PER_MS * FRAME_BYTES)
            for story in stories[:-1]:
                wav.setpos(story["content_end_ms"] * SAMPLES_PER_MS)
                require(wav.readframes(show.GAP_MS * SAMPLES_PER_MS) == silence,
                        "A separator is not exactly one second of silence.")
        proof[kind] = {"file": name, "sha256": private.sha(target),
                       "pcm_sha256": decoded.hexdigest(), "frames": frames}
        print(f"Verified native WAV for {kind}.", flush=True)
    return proof

def assemble(root, staging, folder, verified):
    parent, data, receipt, rehearsal, slices, cue_sha, receipt_sha = verified
    stories, parent_by_id = edition_stories(parent, data["sampler"])
    audio = decode_review_audio(root, staging, rehearsal, parent, data, receipt, slices, stories)
    manifest = {
        "kind": "what-we-carry-home-3080-sampler", "target_toe": TOE, "profile": "3080_safe",
        "story_count": len(stories), "duration_ms": receipt["duration_ms"], "stories": stories,
        "audio": {k: folder + "/" + WAVS[k] for k in WAVS},
        "audio_sha256": {k: audio[k]["sha256"] for k in WAVS}, "plans": {},
        "human_visual_approval": parent["human_visual_approval"],
        "human_ambient_approval": parent["human_ambient_approval"],
        "approved_listening_receipt_sha256": receipt_sha,
        "visual_scope": "exact approved .41 prompts and story-relative cue timing; new live review pending",
        "default_story_crossfade_ms": parent["default_story_crossfade_ms"],
        "default_scene_crossfade_ms": parent["default_scene_crossfade_ms"],
        "source_manifest": private.PLAYLIST_41, "source_manifest_sha256": show.PLAYLIST_SHA,
        "listened_rehearsal_cue_sha256": cue_sha, "gap_colour_enabled": False,
        "silent_gap_after_last_ms": 0, "executable": True, "generation_calls": 0, "changes_5090": 0,
    }
    modes = {}
    for name in show.VISUAL_PATHS:
        approved = parent["plans"][name]
        source = show.pinned_json(root, approved["path"], approved["sha256"], name + " .41 plan")
        scenes, captions = project_clock(source, stories, parent_by_id)
        player, _ = rehearsal_clock(data, source["captions"])
        require([(c["start_ms"], c["end_ms"], c["text"]) for c in captions] ==
                [(c["start_ms"], c["end_ms"], c["text"]) for c in player["captions"]],
                "The native captions do not match the playable rehearsal clock and text.")
        carry_template = source["visual_carry_intervals"][0]
        carried = [{**carry_template, "start_ms": scene["end_ms"], "end_ms": next_start}
                   for scene, next_start in zip(scenes, [s["start_ms"] for s in scenes[1:]] + [manifest["duration_ms"]])
                   if scene["end_ms"] < next_start]
        selected_ids = {story["narration_id"] for story in stories}
        inventory = {
            "stories": receipt["stories"], "duration_ms": receipt["duration_ms"],
            "scenes": sum(scene["narration_id"] in selected_ids for scene in source["scenes"]),
            "captions": receipt["captions"],
        }
        plan = {**source, "episode_id": "what-we-carry-home-s01", "duration_ms": manifest["duration_ms"],
                "playlist_stories": stories, "scenes": scenes, "captions": captions,
                "sampler_inventory": inventory,
                "visual_carry_intervals": carried, "abstract_transition_intervals": [],
                "abstract_transition_ms": 0, "audio_file": manifest["audio"]["voices_only"],
                "soundscape_audio_file": manifest["audio"]["soundscape_only"],
                "combined_audio_file": manifest["audio"]["combined"],
                "audio_sha256": manifest["audio_sha256"], "source_plan_sha256": approved["sha256"],
                "sequencer_module": folder + "/sampler_sequencer.py"}
        if plan["master_track"] == source["audio_file"]:
            plan["master_track"] = plan["audio_file"]
        require(len(scenes) == inventory["scenes"] and len(captions) == inventory["captions"],
                "The retimed scene and caption inventory changed.")
        file = f"{name}-visual-scenes.json"
        blob = json_bytes(plan)
        manifest["plans"][name] = {"path": folder + "/" + file, "sha256": private.digest_bytes(blob),
                                   "scenes": len(scenes), "captions": len(captions)}
        show.verify_visual_path(plan, name, manifest, {row["narration_id"]: row for row in stories})
        if modes:
            show.same_visual_clock(modes["original"], plan, name)
        modes[name] = plan
        new_file(staging / file, blob)
    for kind in ("srt", "vtt"):
        file = f"captions.{kind}"
        ref = show.asset(root, f"{rehearsal}/{file}", f"rehearsal {kind} captions")
        require(private.sha(ref) == receipt["caption_sha256"][kind], "A review caption export changed.")
        new_file(staging / file, ref.read_bytes())
        show.verify_caption_export(staging / file, kind, modes["balanced"]["captions"])
    new_file(staging / "playlist.json", json_bytes(manifest))
    (staging / "runtime").mkdir()
    return manifest, modes, audio
