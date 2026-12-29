"""3080 exhibition controller. No media writes, network calls or generation."""
from dataclasses import replace
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "storytelling.real-december.json").is_file())
BASE = ROOT / "work/storytelling-real-december/continuous-image-hold-136-3080-2026-10-30"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rotation = load("rh_exhibition_order", HERE / "exhibition_41.py")
controller = load("rh_exhibition_parent", BASE / "td_controller.py")
sequencer = load("rh_exhibition_clock", BASE / "boundary_sequencer.py")


class PodcastSequencer(sequencer.PodcastSequencer):
    def __init__(self, plan):
        super().__init__(plan)
        self.route = None
        self.tails = {scene["narration_id"]: scene for scene in self.scenes}

    def tail(self):
        if self.route is not None and self.route.outgoing is not None:
            return self.tails[self.stories[self.route.outgoing]["narration_id"]]
        return None

    def story_at(self, time_ms):
        q = getattr(self, "route", None)
        if q is not None and q.lead:
            return self.stories[q.outgoing]
        return super().story_at(time_ms)

    def at(self, playhead_ms, *, crossfade_ms=None):
        now = int(playhead_ms)
        tail = self.tail()
        if tail is not None and self.route.lead:
            # The physical playhead is in another slot's silence. Never display
            # its unrelated picture, subtitles or prompt during this pre-roll.
            frame = super().at(tail["end_ms"] - 1, crossfade_ms=0)
            return replace(frame, playhead_ms=now, caption_id=None, caption_text="", caption_speaker="",
                           crossfade_ms=0, crossfade_progress=1.0,
                           prompt_layers=tuple(self._scene_layers(tail, 1.0)))
        frame = super().at(now, crossfade_ms=crossfade_ms)
        scene = self.scenes[frame.scene_index]
        if scene["role"] != "story_opening":
            return frame
        # A manual jump is a cold opening. Only an actual audio handoff can
        # supply the departing image, even for nonadjacent and last-to-first joins.
        fade = self._join_fade(scene["duration_ms"]) if tail and self.route is not None and (
            scene["narration_id"] == self.stories[self.route.current]["narration_id"]) else 0
        alpha = min(1.0, max(0, now - scene["start_ms"]) / fade) if fade else 1.0
        weight = alpha * alpha * (3 - 2 * alpha)
        layers = self._scene_layers(tail, 1 - weight) if alpha < 1 else []
        layers += self._scene_layers(scene, weight)
        return replace(frame, crossfade_ms=fade, crossfade_progress=alpha, prompt_layers=tuple(layers))


class PodcastVisualController(controller.PodcastVisualController):
    def __init__(self, owner_comp):
        raw = (HERE / "playlist.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != "__EXHIBITION_SHA__":
            raise ValueError("Exhibition index changed. Rebuild from the reviewed edition.")
        config = json.loads(raw)
        self.config = config
        self.route = rotation.Rotation(config["cards"])
        self.route.reset(bool(owner_comp.op("show_control").par.Exhibition.eval()), 0)
        super().__init__(owner_comp)

    def _load_scene(self, scene_path):
        spec = self.config["plans"][self._visual_path_name()]
        if (Path(scene_path).resolve() != (ROOT / spec["path"]).resolve() or
                hashlib.sha256(Path(scene_path).read_bytes()).hexdigest() != spec["sha256"]):
            raise ValueError("Use the pinned .41 visuals.")
        if not super()._load_scene(scene_path):
            return False
        if self.sequencer.stories != self.config["stories"]:
            raise ValueError("Exhibition clock and source clock differ.")
        self.sequencer.route = self.route
        return True

    def _advance_loop_seed_if_needed(self, playhead_ms):
        # A backwards source seek is not a playlist wrap. tick() owns wraps.
        return

    def _controlled_prompt_layers(self, frame):
        randomize = self._random_seeds_enabled()
        tail = self.sequencer.tail()
        result = []
        for layer in frame.prompt_layers:
            seed = layer.seed
            if randomize:
                previous = self.route.wrapped and tail and layer.scene_id == tail["scene_id"]
                seed = self._derived_seed(seed, self.seed_generation - (1 if previous else 0))
            result.append(replace(layer, seed=int(seed) % 2147483647))
        return result

    def _write_status(self, frame, layers, adapter_state, color_state):
        super()._write_status(frame, layers, adapter_state, color_state)
        status = self.owner_comp.op("status_out")
        status.appendRow(["playlist_mode", "exhibition" if self.route.shuffle else "fixed"])
        status.appendRow(["cycle", self.route.cycle + 1])
        status.appendRow(["playing", self.now_playing()])

    def now_playing(self, seconds=None):
        q = self.route
        index = q.outgoing if q.lead else q.current
        return str(index + 1) + " · " + self.config["stories"][index]["title"]

    def position_label(self, seconds=None):
        q = self.route
        return f"Loop {q.cycle + 1} · {q.position + 1} / {len(q.order)}"

    def elapsed(self, seconds):
        q = self.route
        row = self.config["stories"][q.outgoing if q.lead else q.current]
        if q.lead:
            following = self.config["stories"][q.current]
            end = following["start_ms"] or self.config["duration_ms"]
            return max(0, row["duration_ms"] / 1000 - max(0, end / 1000 - seconds))
        return max(0, seconds - row["start_ms"] / 1000)

    def drive(self, clock, timeline, rate):
        """Move the native audio clock only in a separator; never seek from a parameter expression."""
        control = self.owner_comp.op("show_control")
        if str(control.par.Runtimeprofile.eval()) != "3080_safe" or control.par.Livevariations.eval():
            control.par.Play = False
            raise RuntimeError("This edition requires offline playback.")
        q = self.route
        ms = round(1000 * float(self.owner_comp.par.Playheadsec.eval()))
        rows = self.config["stories"]
        row = rows[q.current]
        preroll_end = row["start_ms"] or rows[-1]["end_ms"]
        in_preroll = q.lead and preroll_end - 1000 <= ms <= preroll_end
        if not in_preroll and not row["start_ms"] <= ms < row["end_ms"]:
            # Manual timeline scrubbing must not leave the order pointing at a different recording.
            q.choose(self.sequencer.story_index_at(ms))
        shuffle = bool(control.par.Exhibition.eval())
        if q.shuffle != shuffle and not q.lead:
            q.reset(shuffle, q.current)
        playing = bool(control.par.Play.eval())
        loop = bool(control.par.Loopplaylist.eval())
        cycle = q.cycle
        seek = q.tick(ms, rows, playing, loop)
        if q.cycle != cycle:
            self.advance_seed_loop()
        if seek == "stop":
            control.par.Play = False
            timeline.par.play = False
        elif seek is not None:
            clock.frame = round(seek * rate / 1000) + 1
        self.update(float(self.owner_comp.par.Playheadsec.eval()))
