"""Build an isolated, paused exhibition rig from the verified 3080 .41 show."""
import argparse
import json
from pathlib import Path
import shutil
import tempfile

from home_podcast import private_handoff as h
from scripts import build_41_story_index as index, sampler_41_archive as archive
from scripts import verify_3080_show_41 as show
from scripts.prepare_41_sampler_native import load_module, source_ids
from scripts.prepare_41_sampler_review import new_file, json_bytes, output_target
from scripts.sampler_41_assets import FORTY_SHA

ROOT = Path(__file__).resolve().parents[1]
TOE = "recovered-exhibition-1.toe"
CONTROL = archive.CONTROL
OWNER = archive.PREFIX
require = show.require
CONTROLLER = "exhibition_41_controller.py"


def once(text, before, after):
    require(text.count(before) == 1, "Unexpected .41 callback or control template")
    return text.replace(before, after)


def add_controls(text):
    lines = text.splitlines()
    require(lines[-1] == "?" and " Exhibition " not in text and ' Playlist 39' in text,
            "Only the original Playlist controls may be extended")
    for old, new, label, order in [
        ("Loopplaylist", "Exhibition", "Exhibition Shuffle", 40),
        ("Nextstory", "Shuffleagain", "Shuffle Remaining Stories", 41),
        ("Currentstory", "Orderposition", "Exhibition Position", 42),
    ]:
        source, = [line for line in lines if f" {old} " in line]
        prefix, suffix = source.split('"', 2)[::2]
        prefix = once(prefix, old, new)
        lines.insert(-1, prefix + '"' + label + '"' + suffix.rsplit(" ", 1)[0] + " " + str(order))
    return "\n".join(lines).replace('"Playlist Elapsed Seconds"', '"Source Clock Seconds"') + "\n"


def settings(text):
    text = archive.par(text, "Play", "off", add=True)
    text = archive.par(text, "Randomseeds", "on", add=True)
    text = archive.par(text, "Exhibition", "on", add=True)
    expr = "parent().op('execute_callbacks').module.get_controller()"
    now = "parent().par.Playheadsec.eval()"
    elapsed, = [l for l in text.splitlines() if l.startswith("Storyelapsed ")]
    text = once(text, elapsed, f"Storyelapsed 67109201 0 {expr}.elapsed({now})")
    fields = {"Currentstory": f"{expr}.now_playing({now})",
              "Orderposition": f"{expr}.position_label({now})"}
    for key, value in fields.items():
        line = f'{key} 67109201 "" {value}'
        if key == "Currentstory":
            old, = [l for l in text.splitlines() if l.startswith(key + " ")]
            text = once(text, old, line)
        else:
            text = once(text, "\n?\n", "\n" + line + "\n?\n")
    return text


def execute_callbacks(code):
    # A source wrap can happen in the middle of an exhibition loop. The
    # controller stops in the actual last gap when Loop Playlist is disabled.
    code = once(code, "        if not desired_play and reset_paused_start:",
                '        if reset_paused_start:\n            op("/local/time").par.rangelimit = "loop"\n'
                '        if not desired_play and reset_paused_start:')
    head, body = code.split("def onStart():", 1)
    head = once(head, "        controller.update(float(parent().par.Playheadsec.eval()))",
                '        controller.drive(op("/project1").time, op("/local/time"), project.cookRate)')
    return head + "def onStart():" + body


def write_native(root, stage, target):
    with tempfile.TemporaryDirectory(prefix="rh-") as tmp:
        source, compiled, check = [Path(tmp) / name for name in ("s.toe", "n.toe", "r.toe")]
        shutil.copyfile(root / h.TOE_41, source)
        require(h.sha(source) == show.TOE_SHA, "Source must be the approved .41")
        tree, toc, paths = archive.expand(source)
        before = {key: h.sha(path) for key, path in paths.items()}
        changed = []

        def read(key):
            return paths[key].read_text(encoding="utf-8")

        def save(key, data):
            if isinstance(data, str):
                data = data.encode("utf-8")
            require(not archive.protected(key) and not h.SECRET.search(data), "Protected native member")
            paths[key].write_bytes(data)
            changed.append(key)

        def dat(key, transform):
            original = paths[key].read_bytes()
            code = transform(archive.decode_dat(original))
            compile(code, key, "exec")
            save(key, archive.encode_dat(original, code))

        bindings = dict(Controllermodule=CONTROLLER, Sequencermodule=CONTROLLER,
                        Playlistmanifest="playlist.json", Livecontroljson="runtime/control.json",
                        Livestatusjson="runtime/status.json", Livecurrentjson="runtime/current.json")
        connector = read(OWNER + ".parm")
        for key, relative in bindings.items():
            connector = archive.par(connector, key, archive.td_literal(target / relative))
        save(OWNER + ".parm", connector)
        save(CONTROL + ".cparm", add_controls(read(CONTROL + ".cparm")))
        save(CONTROL + ".parm", settings(read(CONTROL + ".parm")))
        name = CONTROL + "/playlist_callbacks.parm"
        save(name, once(read(name), 'Restartplaylist Loopplaylist"',
                        'Restartplaylist Loopplaylist Exhibition Shuffleagain"'))
        dat(CONTROL + "/playlist_callbacks.text",
            lambda _: (root / "touchdesigner/exhibition_41_callbacks.py").read_text(encoding="utf-8"))
        dat(OWNER + "/execute_callbacks.text", execute_callbacks)
        # The embedded .41 shim assumes project.folder is the repository root.
        # Resolve that anchor for this edition without modifying the shared file.
        shim = h.checked_path(root, h.RUNTIME_41[1]).read_text(encoding="utf-8")
        shim = once(shim, "Path(project.folder).resolve()", f"Path({str(root)!r})")
        shim += """
_standard_pulse = onPulse
def onPulse(par):
    if par.name == "Restart":
        parent().par.Restartplaylist.pulse()
    else:
        _standard_pulse(par)
"""
        dat(CONTROL + "/control_callbacks.text", lambda _: shim)
        name = "local/set_variables.table"
        table = paths[name].read_bytes()
        require(len(TOE) == len(archive.OLD_NAME) and table.count(b"TOENAME") == 1, "Wrong name table")
        save(name, once(table, archive.OLD_NAME, TOE.encode("ascii")))
        require("play 0 0" in read("local/time.parm").splitlines(), "Source is not paused")
        for node, binding in archive.NATIVE_AUDIO.values():
            route = read(OWNER + "/" + node + ".parm")
            require("playmode 0 locked" in route and "parent().par." + binding in route, "Unlocked audio")
        require(len(changed) == 8 and all(h.sha(path) == before[key] for key, path in paths.items()
                                         if key not in changed), "Unexpected edit outside the exhibition controls")
        count = archive.roundtrip(tree, toc, paths, compiled, check, stage / TOE)
        return dict(sha256=h.sha(stage / TOE), entries=count, unchanged=count - len(changed),
                    changed=changed, saved_paused=True, build=show.BUILD)


def configuration(root, editorial):
    parent = show.pinned_json(root, h.PLAYLIST_41, show.PLAYLIST_SHA, ".41")
    data = index.build_data(root, index.read_editorial(root, editorial))
    cards = [{"source": row["source_story_id"], "themes": row["theme_slugs"]} for row in data["stories"]]
    require(len(cards) == 136 and len({card["source"] for card in cards}) == 135 and
            [r["id"] for r in data["stories"]] == [r["narration_id"] for r in parent["stories"]],
            "The reviewed exhibition inventory changed")
    return dict(profile="3080_safe", target_toe=TOE, source_playlist_sha256=show.PLAYLIST_SHA,
                cards=cards, **{key: parent[key] for key in (
                    "audio", "audio_sha256", "stories", "plans", "story_count", "duration_ms")})


def stage_player(root, stage, config):
    (stage / "runtime").mkdir()
    new_file(stage / "playlist.json", json_bytes(config))
    for name in ("exhibition_41.py", CONTROLLER):
        code = (root / "touchdesigner" / name).read_text(encoding="utf-8")
        if name == CONTROLLER:
            code = once(code, "__EXHIBITION_SHA__", h.sha(stage / "playlist.json"))
        compile(code, name, "exec")
        new_file(stage / name, code.encode("utf-8"))


def audit(root, stage, config):
    player = load_module("rh_exhibition_audit", stage / CONTROLLER)
    result = {}
    for mode, spec in config["plans"].items():
        seq = player.PodcastSequencer.from_path(root / spec["path"])
        require(seq.stories == config["stories"], "Mismatched exhibition clock")
        q = seq.route = player.rotation.Rotation(config["cards"], seed=2013)
        driver = object.__new__(player.PodcastVisualController)
        driver.sequencer, driver.route = seq, q
        driver.seed_salt, driver.seed_generation = 1234, 0
        driver._random_seeds_enabled = lambda: True
        seq.story_crossfade_override_ms = 3000
        openings = {s["narration_id"]: s["scene_id"] for s in seq.scenes if s["role"] == "story_opening"}
        for cue in seq.captions:
            frame = seq.at(cue["start_ms"])
            require(frame.caption_id == cue["caption_id"] and frame.caption_text == cue["text"],
                    "Caption out of sync")
        for previous, scene in zip(seq.scenes, seq.scenes[1:]):
            if previous["narration_id"] == scene["narration_id"]:
                frame = seq.at(scene["start_ms"] + 500, crossfade_ms=3000)
                require(source_ids(frame) == {previous["scene_id"], scene["scene_id"]} and
                        0 < frame.crossfade_progress < 1, "In-story interpolation failed")
        for shuffle in (True, False):
            q.reset(shuffle, 0)
            for _ in range(2 if shuffle else 1):
                check_cycle(driver, seq, q, openings)
        result[mode] = dict(captions=len(seq.captions), scene_joins=len(seq.scenes) - len(openings),
                            shuffled_joins=270, fixed_joins=136, loop_joins_included=3)
    return result


def check_cycle(driver, seq, q, openings):
    def seeds(frame):
        return {(p.scene_id, p.seed) for p in driver._controlled_prompt_layers(frame)}

    rows, old_order = seq.stories, list(q.order)
    sources = [q.cards[i]["source"] for i in old_order]
    if q.shuffle:
        require(len(set(sources)) == len(old_order) == 135, "Repeated history in shuffle")
    else:
        require(old_order == list(range(136)), "Fixed playback differs from .41")
    for index in old_order:
        require(q.current == index and not q.lead, "Wrong exhibition position")
        row = rows[index]
        t = row["end_ms"] - 500
        before = seq.at(t - 1)
        outgoing = seeds(before)
        seek = q.tick(t, rows, True, True)
        if q.wrapped:
            driver.advance_seed_loop()
        incoming = rows[q.current]
        start = incoming["start_ms"]
        landing = t if seek is None else seek
        gap = seq.at(landing + 100)
        require(landing == (start or seq.duration_ms) - 500 and
                before.caption_id is None and gap.caption_id is None and
                seeds(gap) == outgoing and seq.neutral_mix_at(landing) == 0,
                "The seek did not stay in silence or the image changed during the gap")
        q.tick(start, rows, True, True)
        join = seq.at(start + 500, crossfade_ms=3000)
        require(source_ids(join) == source_ids(before) | {openings[incoming["narration_id"]]}
                and outgoing <= seeds(join) and 0 < join.crossfade_progress < 1
                and all(p.weight > 0 for p in join.prompt_layers), "Wrong image or seed at story join")
    require(q.position == 0 and q.wrapped, "Missed the playlist wrap")
    if q.shuffle:
        require(not set(sources[-12:]).intersection(q.cards[i]["source"] for i in q.order[:12])
                and set(q.order).union(old_order) == set(range(136)), "Cooldown or alternate rotation failed")


GUIDE = """# Recovered Homes | Exhibition playback

Close the other show. Open recovered-exhibition-1.toe on the 3080 in
TouchDesigner 2025.32820. Keep this directory and the original .41 assets
in place. This is a local player, not a standalone transfer package.

Start with Show Control > Play. The new project is saved paused.

* Playlist > Exhibition Shuffle starts on: 135 histories in short thematic
  groups per pass. The two recordings of one source alternate across full
  passes. The first 12 histories avoid the previous pass's last 12.
* Turn Exhibition Shuffle off for the .41 order (all 136 recordings).
  Switching keeps the current story. Use Restart Playlist for a fresh start;
  it pauses. Turn off Random Seeds too for the original image seeds.
* Shuffle Remaining Stories only changes the unplayed part of a shuffled
  pass. Previous and Next follow the current order. Jump to Story uses
  original recording numbers; manual navigation can intentionally repeat.
* Exhibition Position tracks the order. Source Clock Seconds is the position
  on the original WAV and will jump during separators in shuffle mode.
  Loop Full Playlist off stops playback in the final separator.
* The three audio sources and three visual paths use the original .41 media.
  The outgoing picture holds through the one-second gap. Story fades start
  with the next story; scene fades and image seeds are independently adjustable.

Live rehearsal: listen through two automatic changes, then switch to fixed
order, jump to #136 and let it wrap to #1 with looping on. Check for clipped
speech, caption mismatches and sudden image changes. Try shuffle again.
Use only one StreamDiffusionTD instance. Offline tests do not verify real
device buffering or live renderer behavior. Close this project and open
podcast.41.toe to return to the approved show.
"""


def prepare(root, editorial, label, *, apply=False):
    root = Path(root).resolve()
    target = output_target(root, label)
    config = configuration(root, editorial)
    rollback = show.asset(root, "podcast.40.toe", ".40")
    require(h.sha(rollback) == FORTY_SHA, "Unrecognized rollback project")
    summary = dict(project=(target / TOE).relative_to(root).as_posix(), profile=config["profile"],
                   recordings=len(config["cards"]), distinct_histories=135, live_review="pending",
                   source_playlist_sha256=show.PLAYLIST_SHA, network_calls=0, media_generation_calls=0,
                   apply=apply)
    if not apply:
        return dict(summary, writes=0)
    preflight = show.verify(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="exhibition-") as tmp:
        stage = Path(tmp) / "edition"
        stage.mkdir()
        stage_player(root, stage, config)
        checks = audit(root, stage, config)
        print("Checked all three clocks and rotations. Building offline native project.", flush=True)
        native = write_native(root, stage, target)
        require(h.sha(rollback) == FORTY_SHA and h.sha(root / h.TOE_41) == show.TOE_SHA,
                "Source projects changed")
        new_file(stage / "START-HERE.md", GUIDE.encode("utf-8"))
        files = {path.name: h.sha(path) for path in stage.iterdir() if path.is_file()}
        report = dict(summary, files=files, native=native, clocks=checks, source_preflight=preflight)
        new_file(stage / "verification.json", json_bytes(report))
        for path in stage.iterdir():
            if path.is_file():
                h.scan(path, path.name)
        require(not target.exists(), "Exhibition output already exists")
        stage.rename(target)
    return dict(summary, sha256=native["sha256"], entries=native["entries"], clocks=checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editorial", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(prepare(ROOT, args.editorial, args.label, apply=args.apply), indent=2))


if __name__ == "__main__":
    main()
