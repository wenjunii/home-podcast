"""Rebuild .41 story-index metadata and a draft sampler from a private review file.

This is a metadata-only tool. It never renders, writes a workbook, changes a
show, grants approval, or contacts a provider or another computer.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

from home_podcast import private_handoff as h
from home_podcast.storytelling_quality import content_digest, personal_story_findings
from scripts import verify_3080_show_41 as show

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_ROOT = "work/storytelling-real-december"
OUTPUT_ROOT = PRIVATE_ROOT + "/audience-index"
INDEX_NAME = "story-index-and-sampler.json"
FORMAT = "recovered-homes-41-story-index-v1"
MAX_REVIEW_BYTES = 4 * 1024 * 1024
MIN_SET_MS = 600_000
MAX_SET_MS = 900_000
MAX_CURATED_MINUTES = 180

THEME_LABELS = {
    "physical-home": "Home and place",
    "migration-displacement": "Leaving and arriving",
    "family-inheritance": "Family and inheritance",
    "language-culture": "Language and culture",
    "housing-precarity": "Housing and stability",
    "exile-return-nostalgia": "Return and longing",
    "objects-food-rituals": "Objects, food and rituals",
    "chosen-community": "Friends and community",
    "online-home": "Online belonging",
    "lost-places": "Lost places",
    "identity-belonging": "Identity and belonging",
    "memory-archive": "Memory and archives",
}
ARCHIVE_FLAGS = {
    "likely_complete": "Likely complete",
    "end_missing": "Ending missing",
    "start_missing": "Beginning missing",
    "both_missing": "Both ends missing",
    "gated_or_preview": "Gated or preview",
}


class IndexErrorDetail(ValueError):
    """A diagnostic that can be printed without exposing review-file contents."""


def require(condition, message):
    if not condition:
        raise IndexErrorDetail(message)


def json_object(path):
    obj = h.read(path)
    require(isinstance(obj, dict), "Expected a JSON object.")
    return obj


def read_editorial(root, path):
    path = Path(path)
    selected = path if path.is_absolute() else root / path
    require(selected.is_relative_to(root), "Use a private review JSON under the storytelling work folder.")
    logical = selected.relative_to(root).as_posix()
    require(logical.startswith(PRIVATE_ROOT + "/") and logical.endswith(".json"),
            "Use a private review JSON under the storytelling work folder.")
    source = h.checked_path(root, logical)
    require(source.is_file(), "Private review file is missing.")
    with source.open("rb") as stream:
        data = stream.read(MAX_REVIEW_BYTES + 1)
    require(len(data) <= MAX_REVIEW_BYTES, "Private review file is too large.")
    require(not h.SECRET.search(data), "Credential pattern in the review file; contents suppressed.")
    value = json.loads(data)
    require(isinstance(value, dict), "Expected a private review JSON object.")
    return value


def load_playback(root):
    """Check pinned metadata and cue/caption clocks; no full WAV reads."""
    playlist = show.pinned_json(root, h.PLAYLIST_41, show.PLAYLIST_SHA, ".41 playlist")
    rows = playlist["stories"]
    require(
        playlist["target_toe"] == h.TOE_41 and playlist["profile"] == "3080_safe"
        and playlist["human_visual_approval"] == playlist["human_ambient_approval"] == "approved_by_user"
        and playlist["executable"] is True
        and playlist["story_count"] == len(rows) == show.STORIES
        and playlist["duration_ms"] == show.DURATION_MS,
        "The approved .41 scope is required.",
    )
    by_id = show.verify_story_clock(rows, playlist["duration_ms"])
    require(set(playlist["plans"]) == set(show.VISUAL_PATHS)
            and set(playlist["audio"]) == set(playlist["audio_sha256"]) == set(show.AUDIO_MODES),
            "The three approved visual paths and audio tracks are required.")
    reference = None
    for mode in show.VISUAL_PATHS:
        entry = playlist["plans"][mode]
        plan = show.pinned_json(root, entry["path"], entry["sha256"], f"{mode} visual plan")
        show.verify_visual_path(plan, mode, playlist, by_id)
        if reference is None:
            reference = plan
        else:
            show.same_visual_clock(reference, plan, mode)
    exports = {}
    for kind in ("srt", "vtt"):
        name = f"{show.CAPTION_BASE}.{kind}"
        show.verify_caption_export(show.asset(root, name, f"{kind} captions"), kind, reference["captions"])
        exports[kind] = name
    for mode in show.AUDIO_MODES:
        show.asset(root, playlist["audio"][mode], f"{mode} WAV")
    return (
        playlist, Counter(row["narration_id"] for row in reference["scenes"]),
        Counter(row["narration_id"] for row in reference["captions"]), exports,
    )


def indexed_assignments(editorial, expected_ids):
    require(editorial.get("format") == FORMAT and editorial.get("playlist_sha256") == show.PLAYLIST_SHA,
            "The private review is not bound to the exact approved .41 playlist.")
    rows = editorial.get("stories")
    require(isinstance(rows, list) and len(rows) == len(expected_ids),
            "The review needs one theme assignment per approved story.")
    indexed = {}
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("id"), str),
                "Invalid theme assignment.")
        key = row["id"]
        require(key in expected_ids and key not in indexed, "Unknown or repeated theme assignment.")
        tags = row.get("theme_slugs")
        require(isinstance(tags, list) and 1 <= len(tags) <= 2
                and all(isinstance(tag, str) and tag in THEME_LABELS for tag in tags)
                and len(set(tags)) == len(tags), "Use one or two distinct reviewed theme slugs.")
        indexed[key] = row
    return indexed


def story_record(root, story, assignment, scenes, captions, *, performance=False):
    number, key = story["number"], h.safe_name(story["narration_id"])
    require("/" not in key, "Invalid narration ID.")
    relative = f"narrations/real-december/{key}"
    directory = h.checked_path(root, relative)
    for filename in ("adaptation.json", "source-job.json", "personal-story-review.json"):
        h.checked_path(root, f"{relative}/{filename}")
    adaptation = json_object(directory / "adaptation.json")
    source = json_object(directory / "source-job.json")
    review = json_object(directory / "personal-story-review.json")
    require(adaptation["narration_id"] == source["narration_id"] == key
            and adaptation["title"] == story["title"], f"Story {number}: title or identity changed.")
    require(isinstance(source.get("source_story_id"), str) and bool(source["source_story_id"])
            and adaptation.get("source_story_id") == source["source_story_id"],
            f"Story {number}: mismatched archive source.")
    source_hash = content_digest(source)
    adaptation_hash = content_digest(adaptation)
    require(review.get("decision") == "approved_personal_story"
            and review.get("source_job_sha256") == source_hash
            and review.get("adaptation_sha256") == adaptation_hash
            and not personal_story_findings(directory, adaptation),
            f"Story {number}: approved personal-story review is missing, stale or incomplete.")
    require(assignment.get("source_job_digest") == source_hash
            and assignment.get("adaptation_digest") == adaptation_hash,
            f"Story {number}: theme labels are not bound to the current review inputs.")

    places = list(dict.fromkeys(
        " ".join(evidence["name"].split()) for evidence in review["reviewed_analysis"].get("locations", [])
    ))
    tags = assignment["theme_slugs"]
    duration = story["content_end_ms"] - story["start_ms"]
    require(0 < duration < 300_000 and duration == story["narration_duration_ms"]
            and story["gap_after_ms"] == show.GAP_MS and scenes[key] and captions[key],
            f"Story {number}: invalid full narration, scene or caption timing.")
    record = {
        "number": number, "id": key, "source_story_id": source["source_story_id"],
        "title": story["title"], "in_ms": story["start_ms"], "out_ms": story["content_end_ms"],
        "duration_ms": duration, "gap_ms": story["gap_after_ms"],
        "theme": THEME_LABELS[tags[0]],
        "related_theme": THEME_LABELS[tags[1]] if len(tags) == 2 else None,
        "theme_slugs": tags, "places": places, "review_verified": True,
        "archive_flag": ARCHIVE_FLAGS[source["source_completeness"]],
        "source_review": relative + "/personal-story-review.json",
        "source_job_digest": source_hash, "adaptation_digest": adaptation_hash,
        "caption_count": captions[key], "scenes_per_visual_path": scenes[key],
    }
    if performance:
        # Use reviewed delivery direction, not a guess about the speaker's identity.
        sections = adaptation["sections"]
        record["performance"] = {
            "energy": adaptation["narrator_profile"]["energy"],
            "intensity": round(100 * sum(s["delivery"]["intensity"] for s in sections) / len(sections)),
            "pace": sections[0]["delivery"]["pace"],
        }
    return record


def clean_text(value, limit, message):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit
            and not any(ord(ch) < 32 for ch in value), message)
    return value.strip()


def set_limit_ms(sampler):
    """An explicit curated target opts in to longer rehearsals. Never trust a supplied clock."""
    if "target_minutes" not in sampler:
        return MAX_SET_MS
    minutes = sampler["target_minutes"]
    require(type(minutes) is int and MAX_SET_MS // 60_000 <= minutes <= MAX_CURATED_MINUTES,
            "Choose a whole-minute target from 15 to 180 minutes.")
    return minutes * 60_000


def draft_sampler(editorial, indexed):
    sampler = editorial.get("sampler")
    require(isinstance(sampler, dict), "A private sampler selection is required.")
    title = clean_text(sampler.get("title"), 160, "Supply a short sampler title.")
    choices = sampler.get("cues")
    require(isinstance(choices, list) and 0 < len(choices) <= len(indexed),
            "Supply the ordered list of sampler stories.")
    found_sources = set()
    by_id = {story["id"]: story for story in indexed}
    elapsed = 0
    cues = []
    for choice in choices:
        require(isinstance(choice, dict) and isinstance(choice.get("id"), str)
                and choice["id"] in by_id, "A sampler cue is not an approved .41 story.")
        story = by_id[choice["id"]]
        require(story["source_story_id"] not in found_sources, "The sampler repeats an archive source.")
        note = clean_text(choice.get("program_note"), 500, "Supply a short note for each sampler cue.")
        found_sources.add(story["source_story_id"])
        if cues:
            elapsed += show.GAP_MS
        end = elapsed + story["duration_ms"]
        cues.append({
            **story, "cue": len(cues) + 1, "set_in_ms": elapsed, "set_out_ms": end,
            "program_note": note,
        })
        elapsed = end
    limit = set_limit_ms(sampler)
    require(MIN_SET_MS <= elapsed <= limit,
            f"Select 10 to {limit // 60_000} minutes of full approved narrations including the between-story gaps.")
    return {
        "title": title, "status": "awaiting cue-sheet review", "duration_ms": elapsed,
        **({"target_minutes": sampler["target_minutes"]} if "target_minutes" in sampler else {}),
        "gap_between_ms": show.GAP_MS, "trailing_gap_ms": 0, "cues": cues,
    }


def build_data(root, editorial, *, performance=False):
    playlist, scenes, captions, exports = load_playback(root)
    rows = playlist["stories"]
    vocabulary = json_object(h.checked_path(root, "config/themes.json"))["themes"]
    require({row["slug"] for row in vocabulary} == set(THEME_LABELS), "The theme vocabulary has changed.")
    assignments = indexed_assignments(editorial, {row["narration_id"] for row in rows})
    stories = [
        story_record(root, row, assignments[row["narration_id"]], scenes, captions, performance=performance)
        for row in rows
    ]
    require(sum(row["duration_ms"] + row["gap_ms"] for row in stories) == playlist["duration_ms"],
            "The index does not reconcile to the approved full show.")
    return {
        "format": FORMAT, "edition": ".41", "playlist_sha256": show.PLAYLIST_SHA,
        "playlist": h.PLAYLIST_41, "show_duration_ms": playlist["duration_ms"],
        "audio": playlist["audio"], "audio_sha256": playlist["audio_sha256"],
        "visual_plans": playlist["plans"], "caption_exports": exports,
        "theme_method": "Editorial discovery labels from the current personal-story reviews.",
        "location_method": "Approved location names whose exact evidence remains in the frozen source job.",
        "stories": stories, "sampler": draft_sampler(editorial, stories), "verification_holds": [],
    }


def prepare(root, editorial_path, label, *, apply=False):
    root = Path(root).absolute()
    require(isinstance(label, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", label)
            and not h.SECRET.search(label.encode()), "Use a fresh, short, non-secret label.")
    relative = f"{OUTPUT_ROOT}/{label}/{INDEX_NAME}"
    output = h.checked_path(root, relative)
    require(not output.parent.exists(), "The output label already exists; choose a new label.")
    data = build_data(root, read_editorial(root, editorial_path))
    encoded = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    require(not h.SECRET.search(encoded), "Credential pattern in the generated metadata; contents suppressed.")
    if apply:
        output.parent.mkdir(parents=True, exist_ok=False)
        with output.open("xb") as stream:
            stream.write(encoded)
    return {
        "output": relative, "apply": apply, "local_files_written": int(apply),
        "stories": len(data["stories"]),
        "stories_with_reviewed_places": sum(bool(row["places"]) for row in data["stories"]),
        "sampler_stories": len(data["sampler"]["cues"]),
        "sampler_duration_ms": data["sampler"]["duration_ms"],
        "sampler_status": data["sampler"]["status"],
        "sha256": h.digest_bytes(encoded), "wav_bytes_rehashed": False,
        "native_changes": 0, "network_calls": 0,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Project checkout with approved local assets")
    parser.add_argument("--editorial", type=Path, required=True, help="Private reviewed story index and cue JSON")
    parser.add_argument("--label", required=True, help="Fresh local output label")
    parser.add_argument("--apply", action="store_true", help="Write new private JSON only; otherwise preview")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.root, args.editorial, args.label, apply=args.apply), indent=2))
    except IndexErrorDetail as error:
        print(f"Story index not rebuilt: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        print("Story index not rebuilt: invalid or unavailable local inputs (contents suppressed).",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
