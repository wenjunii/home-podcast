"""Assemble a new paused .toe offline without opening TouchDesigner."""
from __future__ import annotations

from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

from scripts.sampler_41_assets import TOE, WAVS, private, require, show, PROCESS_FLAGS, FORTY_SHA
from scripts.build_5090_136_native import PREFIX, decode_dat, encode_dat, protected

TD_BIN = Path(r"C:\Program Files\Derivative\TouchDesigner\bin")
CONTROL = PREFIX + "/show_control"
OLD_NAME = b"approved-ambient-136.1.toe"
BASE_ENTRIES = 4349
NATIVE_AUDIO = {
    "voices_only": ("voices_only_audio", "Audiofile"),
    "soundscape_only": ("soundscape_audio", "Soundscapeaudiofile"),
    "combined": ("combined_audio", "Combinedaudiofile"),
}


def native_tool(binary, toe):
    result = subprocess.run([str(TD_BIN / binary), str(toe)], cwd=toe.parent, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=80, creationflags=PROCESS_FLAGS)
    # This build's successful complete expansion can return 1. Completeness
    # and the full roundtrip, not an exit code alone, are the acceptance gates.
    require(result.returncode in (0, 1), f"{binary} did not complete.")


def expand(toe):
    native_tool("toeexpand.exe", toe)
    tree = Path(str(toe) + ".dir")
    toc = Path(str(toe) + ".toc")
    require(tree.is_dir() and toc.is_file(), "Native archive did not expand.")
    names = toc.read_text(encoding="utf-8").splitlines()
    require(len(names) == BASE_ENTRIES and len(set(n.casefold() for n in names)) == len(names),
            "Incomplete or duplicate native archive entries; use a short private scratch path.")
    paths = {}
    for name in names:
        path = tree / private.safe_name(name)
        require(path.is_file() and path.resolve().is_relative_to(tree.resolve()),
                "Missing or unsafe expanded native archive member.")
        paths[name] = path
    require("build 2025.32820" in paths[".build"].read_text(encoding="utf-8").splitlines()
            and "local/time.parm" in paths and "local/set_variables.table" in paths
            and PREFIX + "/StreamDiffusionTD2.n" in paths,
            "Native archive is not the complete saved 2025.32820 rig.")
    return tree, toc, paths


def par(text, name, value, *, add=False):
    pattern = re.compile(r"(?m)^" + re.escape(name) + r" (\d+) [^\r\n]*$")
    found = list(pattern.finditer(text))
    if len(found) == 1:
        return pattern.sub(lambda match: f"{name} {match[1]} {value}", text)
    require(not found and add and text.endswith("?\n"), "A native playback parameter has unexpected serialization.")
    return text[:-2] + f"{name} 67108928 {value}\n?\n"


def td_literal(path):
    # The current workstation's path has no spaces. Match the approved .41
    # .parm encoding exactly, rather than changing the parameter mode.
    spelling = str(path)
    require(spelling.isascii() and all(c not in spelling for c in (" ", '"', "\r", "\n")),
            "Use the original 3080 project path for this native sampler.")
    return spelling.replace("\\", "\\\\")


def quote_label(text):
    require(not any(ord(c) < 32 for c in text), "Invalid label in the approved story menu.")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def replace_story_menu(text, old_count, choices):
    matcher = re.compile(r"(?m)^(\d+ Storychoice [^\r\n]+? Playlist 4097) "
                         + str(old_count) + r" (story1 [^\r\n]+) 29$")
    matches = list(matcher.finditer(text))
    require(len(matches) == 1, "Could not isolate the original story menu.")
    tokens = shlex.split(matches[0][2])
    require(tokens[::2] == [f"story{i}" for i in range(1, old_count + 1)] and len(tokens) == 2 * old_count,
            "Existing story menu does not match its approved scope.")
    names, labels = map(list, zip(*choices))
    require(len(set(names)) == len(names) and all(re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in names),
            "Invalid native menu item name.")
    fields = " ".join(f"{key} {quote_label(label)}" for key, label in choices)
    replacement = f"{matches[0][1]} {len(labels)} {fields} 29"
    parsed = shlex.split(replacement)
    require(parsed[17:-1:2] == names and parsed[18:-1:2] == labels, "Retimed story menu did not roundtrip.")
    return matcher.sub(lambda _: replacement, text)


def story_choices(stories):
    return [(f"story{i}", f"{i:03d}. {story['title']}") for i, story in enumerate(stories, 1)]


def new_menu(text, titles):
    return replace_story_menu(text, 136, story_choices([{"title": title} for title in titles]))


def roundtrip(tree, toc, paths, collapsed, check, destination):
    expected = {name: private.sha(path) for name, path in paths.items()}
    scratch = collapsed.parent.resolve()
    candidate_tree = Path(str(collapsed) + ".dir")
    candidate_toc = Path(str(collapsed) + ".toc")
    require(tree.resolve().parent == scratch and toc.resolve().parent == scratch
            and candidate_tree.parent == candidate_toc.parent == scratch
            and not candidate_tree.exists() and not candidate_toc.exists(), "Invalid temporary native build destination.")
    tree.rename(candidate_tree)
    toc.rename(candidate_toc)
    native_tool("toecollapse.exe", collapsed)
    require(collapsed.is_file(), "Offline compiler did not create a native project.")
    shutil.copy2(collapsed, check)
    _, _, reopened = expand(check)
    require(reopened.keys() == expected.keys()
            and all(private.sha(reopened[name]) == digest for name, digest in expected.items()),
            "Re-expanded native project differs from the staged archive.")
    with destination.open("xb") as output, collapsed.open("rb") as native_file:
        shutil.copyfileobj(native_file, output)
    require(private.sha(destination) == private.sha(collapsed), "Saved sampler TOE did not match the native compiler.")
    return len(expected)


PLAYLIST_HELPER = '''
import hashlib
import json
import math
from pathlib import Path


def _rig():
    if str(app.build) != "2025.32820" or str(project.name) != "what-we-carry-home-s01.toe":
        raise RuntimeError("Open only the separate sampler in TouchDesigner 2025.32820.")
    owner = op("/project1/podcast_visualizer")
    control = owner.op("show_control")
    if (str(control.par.Runtimeprofile.eval()) != "3080_safe" or control.par.Livevariations.eval()
            or Path(str(owner.par.Playlistmanifest.eval())).resolve() != Path(project.folder).resolve() / "playlist.json"):
        raise RuntimeError("The isolated sampler bindings and 3080-safe profile are required.")
    return owner, control


def controller():
    owner, _ = _rig()
    encoded = Path(str(owner.par.Playlistmanifest.eval())).read_bytes()
    if hashlib.sha256(encoded).hexdigest() != "__APPROVED_PLAYLIST_SHA__":
        raise RuntimeError("The approved sampler playlist changed.")
    manifest = json.loads(encoded)
    current = owner.op("execute_callbacks").module.get_controller()
    if (current.sequencer.stories != manifest["stories"]
            or len(current.sequencer.stories) != manifest["story_count"]
            or current.sequencer.duration_ms != manifest["duration_ms"]):
        raise RuntimeError("The expected approved sampler clock is required.")
    return current


def jump_story(number):
    owner, control = _rig()
    current = controller()
    if not 1 <= int(number) <= len(current.sequencer.stories):
        raise ValueError("Select a story from the approved sampler menu.")
    story = current.sequencer.stories[int(number) - 1]
    op("/project1").time.frame = math.ceil(story["start_ms"] / 1000 * project.cookRate) + 1
    op("/local/time").par.play = bool(control.par.Play.eval())
    current.update(float(owner.par.Playheadsec.eval()))
    return story


def navigate(delta):
    owner, control = _rig()
    seq = controller().sequencer
    at = seq.navigate(owner.par.Playheadsec.eval() * 1000, delta, loop=bool(control.par.Loopplaylist.eval()))
    return jump_story(seq.story_at(at)["number"])


def configure_loop():
    _, control = _rig()
    op("/local/time").par.rangelimit = "loop" if control.par.Loopplaylist.eval() else "hold"

'''


def write_native(root, staging, target, manifest):
    original = show.asset(root, private.TOE_41, "approved native .41")
    rollback = show.asset(root, "podcast.40.toe", "preserved native .40")
    require(private.sha(original) == show.TOE_SHA and private.sha(rollback) == FORTY_SHA,
            "The approved .41/.40 native inputs differ from their saved hashes.")
    audio = {name: target / value for name, value in WAVS.items()}
    visuals = {name: target / f"{name}-visual-scenes.json" for name in show.VISUAL_PATHS}
    with tempfile.TemporaryDirectory(prefix="rh-") as folder:
        scratch = Path(folder).resolve()
        source, collapsed, check = [scratch / f"{name}.toe" for name in ("s", "n", "r")]
        shutil.copy2(original, source)
        tree, toc, paths = expand(source)
        before = {name: private.sha(path) for name, path in paths.items()}
        changed = set()

        def save(name, value):
            data = value.encode("utf-8") if isinstance(value, str) else value
            require(not private.SECRET.search(data) and not protected(name),
                    "Unexpected non-owned native edit or credential-shaped data.")
            paths[name].write_bytes(data)
            changed.add(name)

        connector = PREFIX + ".parm"
        text = paths[connector].read_text(encoding="utf-8")
        bindings = {
            "Playlistmanifest": target / "playlist.json", "Scenejson": visuals["original"],
            "Canonicalvisuals": visuals["original"], "Humanfigurejson": visuals["human_figures"],
            "Canonicalhumanvisuals": visuals["human_figures"], "Balancedjson": visuals["balanced"],
            "Sequencermodule": target / "sampler_sequencer.py",
            "Livecontroljson": target / "runtime/control.json", "Livestatusjson": target / "runtime/status.json",
            "Livecurrentjson": target / "runtime/current.json",
        }
        for kind, (_, binding) in NATIVE_AUDIO.items():
            bindings[binding] = audio[kind]
        for key, value in bindings.items():
            text = par(text, key, td_literal(value))
        save(connector, text)

        name = CONTROL + ".cparm"
        save(name, new_menu(paths[name].read_text(encoding="utf-8"), [row["title"] for row in manifest["stories"]]))
        name = CONTROL + ".parm"
        text = paths[name].read_text(encoding="utf-8")
        require(text.count(" / 136 ") == 1 and "Runtimeprofile 67109184 3080_safe" in text
                and "Livevariations 67109184 off" in text, "The source control profile or counter differs.")
        text = text.replace(" / 136 ", f" / {manifest['story_count']} ")
        for key, value in (("Play", "off"), ("Storychoice", "story1")):
            text = par(text, key, value, add=True)
        save(name, text)

        name = CONTROL + "/playlist_callbacks.text"
        original_dat = paths[name].read_bytes()
        parts = decode_dat(original_dat).splitlines(keepends=True)
        require(parts[0].startswith("exec(compile(open(") and "approved-ambient-136-3080-2026-11-24" in parts[0],
                "Could not find the approved navigation callback wrapper.")
        code = PLAYLIST_HELPER.replace("__APPROVED_PLAYLIST_SHA__", private.sha(staging / "playlist.json"))
        code += "".join(parts[1:])
        compile(code, "sampler_playlist_callbacks", "exec")
        save(name, encode_dat(original_dat, code))

        for kind, (node, key) in NATIVE_AUDIO.items():
            name = PREFIX + "/" + node + ".parm"
            text = paths[name].read_text(encoding="utf-8")
            match = re.compile(r'(?m)^file (\d+) .+? ("?parent\(\)\.par\.' + key + r'(?:\.eval\(\))?"?)$')
            require(len(match.findall(text)) == 1 and "playmode 0 locked" in text,
                    "Native timeline-locked audio route differs.")
            text = match.sub(lambda m: f"file {m[1]} {td_literal(audio[kind])} {m[2]}", text)
            save(name, text)

        name = "local/time.parm"
        text = paths[name].read_text(encoding="utf-8")
        require(all(line in text.splitlines() for line in ("play 0 0", "rate 17 60 cookRate()",
                                                           "end 0 716325", "rangeend 0 716325")),
                "Source native timeline is not the paused 60 fps .41 clock.")
        end_frame = (manifest["duration_ms"] * 60 + 999) // 1000 + 1
        for key in ("end", "rangeend"):
            text = par(text, key, str(end_frame))
        save(name, text)
        name = "local/set_variables.table"
        values = paths[name].read_bytes()
        new_name = TOE.encode("ascii")
        require(len(OLD_NAME) == len(new_name) and values.count(OLD_NAME) == 1
                and values.count(b"TOENAME") == 1, "Unexpected native project name table.")
        save(name, values.replace(OLD_NAME, new_name))

        require(len(changed) == 9 and not any(protected(name) for name in changed)
                and all(private.sha(paths[name]) == digest for name, digest in before.items() if name not in changed),
                "Native modification changed more than the authorized playback bindings.")
        members = roundtrip(tree, toc, paths, collapsed, check, staging / TOE)
    require(private.sha(original) == show.TOE_SHA and private.sha(rollback) == FORTY_SHA,
            "A pre-existing native project changed.")
    return {
        "touchdesigner_build": "2025.32820", "new_toe": TOE, "sha256": private.sha(staging / TOE),
        "archive_entries_roundtripped": members, "native_entries_rebound": sorted(changed),
        "unchanged_archive_entries": members - len(changed), "protected_renderer_audio_spout_unchanged": True,
        "timeline_end_frame": end_frame, "fps": 60, "saved_paused": True,
        "live_variations": False, "touchdesigner_opened": False, "model_servers_started": False,
    }
