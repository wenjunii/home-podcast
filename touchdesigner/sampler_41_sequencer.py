"""Approved 3080 samplers only; preserves .41's post-onset image interpolation."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

ROOT = next(path for path in Path(__file__).resolve().parents
            if (path / "storytelling.real-december.json").is_file()
            and (path / "touchdesigner/podcast_sequencer.py").is_file())
spec = importlib.util.spec_from_file_location(
    "rh_sampler_playlist_base", ROOT / "touchdesigner/storytelling_playlist_sequencer.py")
base = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = base
spec.loader.exec_module(base)


class PodcastSequencer(base.PodcastSequencer):
    def __init__(self, plan):
        if (plan.get("episode_id") != "what-we-carry-home-s01"
                or plan.get("project_variant") != "3080"
                or plan.get("story_transition_policy") != "continuous_post_onset_crossfade"
                or plan.get("hold_visual_gaps_edition") is not True
                or plan.get("all_join_interpolation_edition") is not True
                or plan.get("five_second_opening_edition") is not True
                or plan.get("prompt_policy", {}).get("minimum_scene_duration_ms") != 5000):
            raise ValueError("Use only an approved 3080 sampler.")
        inventory = plan.get("sampler_inventory")
        if not isinstance(inventory, dict) or inventory != {
            "stories": len(plan["playlist_stories"]), "duration_ms": plan["duration_ms"],
            "scenes": len(plan["scenes"]), "captions": len(plan["captions"]),
        } or inventory["stories"] < 2:
            raise ValueError("Unexpected sampler cue inventory.")
        self.story_crossfade_override_ms = None
        self.loop_carry_enabled = False
        self.loop_enabled = True
        super().__init__(plan)
        self._join_indices = {
            i for i, scene in enumerate(self.scenes) if i
            and scene["narration_id"] != self.scenes[i - 1]["narration_id"]
        }
        by_story = {story["narration_id"]: story for story in self.stories}
        if len(by_story) != len(self.stories):
            raise ValueError("Repeated sampler story.")
        for index, story in enumerate(self.stories, 1):
            first = next((scene for scene in self.scenes if scene["narration_id"] == story["narration_id"]), None)
            gap = 1000 if index < len(self.stories) else 0
            if (story["number"] != index or first is None or first["role"] != "story_opening"
                    or first["start_ms"] != story["start_ms"]
                    or story["gap_after_ms"] != gap or story["end_ms"] - story["content_end_ms"] != gap
                    or story["content_end_ms"] - story["start_ms"] != story["narration_duration_ms"]):
                raise ValueError("Story openings and narration durations must match the listened sequence.")
        for scene in self.scenes:
            story = by_story[scene["narration_id"]]
            start, end = scene["start_ms"], scene["end_ms"]
            if (scene["duration_ms"] != end - start or end - start < 5000
                    or not story["start_ms"] <= start < end <= story["content_end_ms"]
                    or end > scene["semantic_latest_ms"]):
                raise ValueError("A sampler scene exceeds its source-backed interval.")

    def _validate(self):
        previous_end, held = 0, []
        for scene in self.scenes:
            start, end = scene["start_ms"], scene["end_ms"]
            if not 0 <= previous_end <= start < end <= self.duration_ms:
                raise ValueError("Overlapping or out-of-range sampler scene.")
            if start > previous_end:
                held.append((previous_end, start))
            not_before = [gate["not_before_ms"] for gate in scene["material_gates"]]
            not_before.append(scene.get("speech_anchor", {}).get("not_before_ms", 0))
            if start < max(not_before):
                raise ValueError("An incoming image precedes its spoken cue.")
            previous_end = end
        if previous_end < self.duration_ms:
            held.append((previous_end, self.duration_ms))
        declared = [(row["start_ms"], row["end_ms"]) for row in self.plan["visual_carry_intervals"]]
        if held != declared:
            raise ValueError("An uncovered interval lacks explicit previous-image hold provenance.")

    def _join_fade(self, duration):
        requested = self._requested_crossfade_ms(
            self.story_crossfade_override_ms, fallback=int(self.plan["story_crossfade_ms"]))
        return min(requested, max(0, int(duration) // 2))

    def _loop_transition(self, index, time_ms, override_ms):
        if not self.loop_carry_enabled or not self.loop_enabled or index != 0:
            return None
        first = self.scenes[0]
        fade = self._join_fade(first["duration_ms"])
        elapsed = time_ms - first["start_ms"]
        return (fade, elapsed / fade) if fade > 0 and 0 <= elapsed < fade else None

    def _effective_crossfade_ms(self, index, duration, override_ms):
        if index == 0:
            return 0
        if index in self._join_indices:
            return self._join_fade(duration)
        scene = self.scenes[index]
        requested = self._requested_crossfade_ms(override_ms, fallback=int(scene.get("crossfade_in_ms", 3000)))
        return min(requested, max(0, int(duration) // 2))

    def is_abstract_at(self, time_ms):
        return False

    def in_story_gap(self, time_ms):
        return int(time_ms) >= self.story_at(time_ms)["content_end_ms"]

    def neutral_mix_at(self, time_ms):
        return 0.0

    def output_opacity_at(self, time_ms, fade_ms=None):
        return 1.0
