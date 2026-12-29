import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
import wave
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from scripts import build_41_story_library as library
from scripts.story_library_41_client import CLIENT, LOGIC


def fixture():
    stories = []
    for number, start in enumerate((0, 16_000), 1):
        stories.append(dict(
            id=f"rec-{number}", number=number, title=f"Story {number}", places=["Café"],
            theme_slugs=["test"], in_ms=start, out_ms=start + 15_000, duration_ms=15_000,
            source_story_id=f"source{number}", source_job_digest="a" * 64, adaptation_digest="b" * 64,
            caption_count=2, scenes_per_visual_path=2,
        ))
    plans = {}
    for mode in library.show.VISUAL_PATHS:
        plans[mode] = {
            "captions": [dict(narration_id=s["id"], text=text,
                              start_ms=s["in_ms"] + start, end_ms=s["in_ms"] + end)
                         for s in stories for start, end, text in
                         [(0, 2000, "I didn't"), (3000, 8500, "forget my kitchen.")]],
            "scenes": [dict(narration_id=s["id"], start_ms=s["in_ms"] + start,
                            end_ms=s["in_ms"] + end, prompt={"chunks": [{"text": f"{mode} {start}"}]})
                       for s in stories for start, end in [(0, 5000), (8000, 15000)]],
        }
    return {"stories": stories, "show_duration_ms": 32000}, plans


class TestStoryLibrary(unittest.TestCase):
    def test_local_boundaries_paths_and_metadata_minimization(self):
        data, plans = fixture()
        data["stories"][1]["source_review"] = "private-file"
        snapshot = deepcopy(plans)
        story = library.story_cues(data, plans)[1]
        self.assertEqual(story["captions"][1]["start"], 3000)
        self.assertEqual(story["scenes"][0]["end"], 5000)
        self.assertEqual(story["scenes"][1]["prompts"]["human_figures"], "human_figures 8000")
        self.assertNotIn("source_review", story)
        self.assertEqual(plans, snapshot)

    def test_divergent_paths_empty_prompts_and_cues_outside_story_fail(self):
        for issue in ("drift", "empty", "bounds"):
            data, plans = fixture()
            if issue == "drift":
                plans["original"]["scenes"][2]["start_ms"] -= 1
            elif issue == "empty":
                plans["balanced"]["scenes"][3]["prompt"]["chunks"] = []
            else:
                for plan in plans.values():
                    plan["captions"][-1]["end_ms"] = 32_000
            with self.subTest(issue=issue), self.assertRaises(library.show.CheckError):
                library.story_cues(data, plans)

    def test_inline_caption_and_prompt_never_become_markup(self):
        value = {"caption": "I said </script><script>alert(1)</script> & <b>no</b>."}
        html = library.render_page(value).decode()
        payload = re.search(r'id="library-data">(.*?)</script>', html)[1]
        self.assertNotIn("<", payload)
        self.assertEqual(json.loads(payload), value)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn(".innerHTML", CLIENT)
        self.assertNotIn("@@CLIENT@@", html)

    def test_markup_contains_controls_and_icon_references(self):
        html = library.render_page({}).decode()
        ids = re.findall(r'\bid="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        references = re.findall(r'\bget\("([^"]+)"\)', CLIENT) + re.findall(r'href="#([^"]+)"', html)
        self.assertFalse(set(references).difference(ids))

    @unittest.skipUnless(shutil.which("node"), "Node required for offline JavaScript unit tests")
    def test_switch_seek_and_stop_with_an_audio_test_double(self):
        harness = r"""
const assert = require("node:assert/strict");
const data = {duration:32000, gap:1000, tracks:{combined:"mix.wav", voices_only:"voice.wav"}};
const first = {in_ms:0, duration_ms:15000}, second = {in_ms:16000, duration_ms:15000};
let audio, ready, failed, playing, position, waiting=null, raf=0, delay, next, run=null;
let mode="combined", current=second;
class Audio {
  constructor(){ this.duration=32; this.paused=true; }
  pause(){ this.paused=true; }
  play(){ this.paused=false; return Promise.resolve(); }
  load() {}
  removeAttribute() {}
}
function controls(value){ playing=value; }
function draw(ms){ position=ms; }
function updateVolume(){}
function renderWave(){}
function get(){ return {}; }
function cancelAnimationFrame(){}
function requestAnimationFrame(){ return 1; }
function setTimeout(fn,ms){ next=fn; delay=ms; return 42; }
function clearTimeout(){ next=null; }
function updateNavigation(){}
function selectStory(s,ms,resume){ current=s; loadTrack(ms,resume); }
"""
        checks = r"""
loadTrack(3000,false);
assert.equal(audio.src,"mix.wav#t=16,31");
audio.onloadedmetadata();
assert.equal(audio.currentTime,19);
assert.equal(audio.paused,true);
begin();
audio.currentTime=22;
tick();
assert.equal(position,6000);
const old=audio;
mode="voices_only";
loadTrack(position,playing);
old.onerror();
audio.onloadedmetadata();
assert.equal(audio.src,"voice.wav#t=16,31");
assert.equal(audio.currentTime,22);
assert.equal(playing,true);
assert.equal(old.paused,true);
seek(7200);
assert.equal(audio.currentTime,23.2);
audio.currentTime=31;
tick();
assert.equal(playing,false);
assert.equal(audio.paused,true);
assert.equal(position,15000);
begin();
assert.equal(audio.currentTime,16);
run=[second,first];
audio.currentTime=31;
audio.ontimeupdate();
assert.equal(delay,1000);
assert.equal(audio.paused,true);
next();
assert.equal(current,first);
audio.duration=30;
audio.onloadedmetadata();
assert.equal(failed,true);
assert.equal(playing,false);
"""
        transport = CLIENT[CLIENT.index("function cancelWait"):CLIENT.index("function updateVolume")]
        subprocess.run([shutil.which("node"), "-"], input=(harness + transport + checks).encode(),
                       check=True, timeout=10)

    def test_waveform_uses_only_selected_story_samples(self):
        wav = io.BytesIO()
        with wave.open(wav, "wb") as out:
            out.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
            out.writeframes(b"\xff\x1f\xff\x7f" * 48_000 + bytes(48_000 * 4))
        wav.seek(0)
        with wave.open(wav) as audio:
            self.assertEqual(library.waveform(audio, 1000, 1000), [0] * library.BARS)
            self.assertEqual(library.waveform(audio, 0, 1000), [100] * library.BARS)
            with self.assertRaises(library.show.CheckError):
                library.waveform(audio, 1500, 1000)

    def test_verify_rejects_unsafe_missing_or_conflicting_targets_before_build(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for label in ("../outside", "missing", "", "nested/label"):
                with self.subTest(label=label), self.assertRaises(library.show.CheckError):
                    library.build(root, "fixture", label, verify=True)
            with self.assertRaisesRegex(library.show.CheckError, "Cannot write and verify"):
                library.build(root, "fixture", "new", verify=True, apply=True)
            self.assertEqual(list(root.iterdir()), [])

    def test_preview_build_and_read_only_verification(self):
        data, plans = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            data["visual_plans"] = {mode: {"path": mode, "sha256": mode} for mode in plans}
            data["audio"] = {mode: "audio/" + mode + ".wav" for mode in library.show.AUDIO_MODES}
            data["audio_sha256"] = {}
            (root / "audio").mkdir()
            for name in data["audio"].values():
                with wave.open(str(root / name), "wb") as out:
                    out.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                    out.writeframes(bytes(48_000 * 32 * 4))
            with patch.object(library.index, "build_data", return_value=data), \
                    patch.object(library.index, "read_editorial", return_value={}), \
                    patch.object(library.show, "pinned_json", side_effect=lambda r, p, d, m: plans[m]), \
                    patch.object(library.show, "verify") as verify:
                info = library.build(root, "fixture", "private")
                page = root / info["page"]
                self.assertFalse(page.parent.exists())
                verify.assert_not_called()
                result = library.build(root, "fixture", "private", apply=True)
                verify.assert_called_once_with(root)
                self.assertEqual(result["page_sha256"], library.private.sha(page))
                self.assertEqual({p.name for p in page.parent.iterdir()}, {"verification.json", "index.html"})
                payload = json.loads(re.search(r'id="library-data">(.*?)</script>', page.read_text("utf8"))[1])
                for mode, path in payload["tracks"].items():
                    self.assertEqual((page.parent / path).resolve(), root / data["audio"][mode])
                with self.assertRaisesRegex(library.show.CheckError, "already exists"):
                    library.build(root, "fixture", "private", apply=True)

                receipt = page.with_name("verification.json")
                original = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (page, receipt)}
                with patch.object(library.review, "new_file", side_effect=AssertionError("Unexpected write")):
                    checked = library.build(root, "fixture", "private", verify=True)
                self.assertTrue(checked["verified"])
                self.assertEqual(checked["local_files_written"], 0)
                self.assertEqual(checked["page_sha256"], result["page_sha256"])
                for p, contents in original.items():
                    self.assertEqual((p.read_bytes(), p.stat().st_mtime_ns), contents)

                receipt.write_bytes(b"{}")
                with self.assertRaisesRegex(library.show.CheckError, "receipt differs"):
                    library.build(root, "fixture", "private", verify=True)
                page.write_bytes(original[page][0].replace(b"Story 1", b"Story X"))
                changed = {**result, "page_sha256": library.private.sha(page)}
                receipt.write_bytes(library.review.json_bytes(changed))
                with self.assertRaisesRegex(library.show.CheckError, "page differs"):
                    library.build(root, "fixture", "private", verify=True)
                self.assertEqual(library.private.sha(page), changed["page_sha256"])

    @unittest.skipUnless(shutil.which("node"), "Node required for offline JavaScript unit tests")
    def test_curator_exact_fit_duplicate_alternatives_and_seeded_roundtrip(self):
        check = r"""
const assert = require("node:assert/strict");
const story = (id, ms, theme, source=id) => ({
  id, title:id, source_story_id:source, duration_ms:ms, places:[], theme_slugs:[theme],
  performance:{energy:"medium",intensity:45,pace:"measured"}, scenes:[{}], captions:[{text:"I remember."}]
});
const stories = [story("a",245000,"home","shared"),story("b",199000,"home","shared"),
  story("c",199000,"home"),story("d",249000,"away"),story("e",250000,"away")];
const data = {format:"test",playlist_sha256:"fixture",gap:1000,maximum:900000,maxMinutes:180,
  themes:{home:"Home",away:"Away"},stories};
const before = JSON.stringify(data);
const base = {minutes:15,theme:"",seed:0,fill:false};
const pick = curate(data, base);
assert.equal(setTime(pick, data.gap),900000);
assert.deepEqual(pick.map(s=>s.id).sort(),["b","c","d","e"]);
assert.deepEqual(curate(data, base),pick);
assert.equal(JSON.stringify(data),before);
const theme = {...base,theme:"home"};
const strict = curate(data, theme);
assert.equal(setTime(strict,data.gap),445000);
assert.ok(strict.every(s=>s.theme_slugs.includes("home")));
const fill = curate(data,{...theme,fill:true});
assert.equal(fill[0].theme_slugs[0],"home");
assert.equal(fill.length,3);
assert.equal(new Set(fill.map(s=>s.source_story_id)).size,3);
assert.ok(setTime(fill,data.gap)<=900000);
assert.deepEqual(curate({...data,stories:[]},base),[]);
for (const edit of [{minutes:14},{minutes:181},{minutes:15.5},{theme:"toString"},
                    {seed:-1},{seed:1.2},{seed:1000000000},{fill:1}]) {
  assert.throws(()=>curate(data,{...base,...edit}));
}
const larger = {...data,stories:Array.from({length:30},(_,i)=>story("n"+i,119000,"home"))};
const recipe = {...base,minutes:30,seed:35};
const chosen = curate(larger,recipe);
assert.equal(chosen.length,15);
assert.notDeepEqual(curate(larger,{...recipe,seed:36}),chosen);
const draft = draftData(larger,"Set",[],chosen,true,recipe);
const reload = draftState(larger,JSON.parse(JSON.stringify(draft)));
assert.equal(draft.sampler.status,"awaiting cue-sheet review");
assert.equal(draft.sampler.target_minutes,30);
assert.deepEqual(reload.recipe,recipe);
assert.deepEqual(curate(larger,reload.recipe),reload.selected);
draft.sampler.target_minutes=60;
assert.throws(()=>draftState(larger,draft));
"""
        subprocess.run([shutil.which("node"), "-"], input=(LOGIC + check).encode(), check=True, timeout=10)

    @unittest.skipUnless(shutil.which("node"), "Node required for offline JavaScript unit tests")
    def test_search_cue_holds_and_private_draft_roundtrip(self):
        data, plans = fixture()
        conf = {
            "format": library.index.FORMAT, "playlist_sha256": library.show.PLAYLIST_SHA,
            "stories": library.story_cues(data, plans), "themes": {"test": "Places"},
        }
        check = r"""
const assert = require("node:assert/strict");
const [a,b] = data.stories;
const entry = searchable(a, data.themes);
assert.equal(findStory(entry, fold("FoRgEt")).cue, 1);
assert.equal(findStory(entry, fold("didn’t forget")).cue, 0);
assert.equal(findStory(entry, fold("cafe")).hit, true);
assert.equal(findStory(entry, fold("places")).hit, true);
assert.equal(findStory(entry, fold("missing")).hit, false);
assert.deepEqual(activeCues(b, 2000), {caption:-1,scene:0,held:false});
assert.deepEqual(activeCues(b, 5000), {caption:1,scene:0,held:true});
assert.deepEqual(activeCues(b, 8000), {caption:1,scene:1,held:false});
assert.equal(setTime([],1000), 0);
assert.equal(setTime([b,a],1000), 31000);
assert.equal(clock(643020,true),"10:43.020");
const draft = draftData(data,"Draft",new Set([a.id]),[b,a],true);
const copy = draftState(data,JSON.parse(JSON.stringify(draft)));
assert.deepEqual(copy.selected,[b,a]);
assert.deepEqual([...copy.saved],[a.id]);
assert.throws(()=>draftState(data,{...draft, playlist_sha256:"other"}));
assert.throws(()=>draftState(data,{...draft, bookmarks:["unknown"]}));
assert.throws(()=>draftState(data,draftData(data,"Draft",[],[a,a],false)));
assert.throws(()=>draftState({...data,stories:[a,{...b,source_story_id:a.source_story_id}]},draft));
process.stdout.write(JSON.stringify(draft));
"""
        node = shutil.which("node")
        subprocess.run([node, "--check"], input=CLIENT.encode(), check=True, timeout=10)
        result = subprocess.run([node, "-"], input=(LOGIC + "\nconst data=" + json.dumps(conf) + ";\n" + check).encode(),
                                capture_output=True, check=True, timeout=10)
        draft = json.loads(result.stdout)
        self.assertEqual(draft["sampler"]["status"], "awaiting cue-sheet review")
        self.assertEqual([s["id"] for s in draft["sampler"]["cues"]], ["rec-2", "rec-1"])
        self.assertNotIn("captions", result.stdout.decode())
        self.assertNotIn("prompts", result.stdout.decode())
        self.assertNotIn("tracks", result.stdout.decode())


if __name__ == "__main__":
    unittest.main()
