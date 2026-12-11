from pathlib import Path
import shlex
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts import prepare_41_sampler_rehearsal as rehearsal
from scripts import sampler_41_archive as archive
from touchdesigner import sampler_41_rehearsal as runtime


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {"story_count": 3, "duration_ms": 41_000, "stories": [
            {"number": 1, "title": "First", "narration_id": "a", "start_ms": 0, "gap_after_ms": 1000},
            {"number": 2, "title": "Second", "narration_id": "b", "start_ms": 16_000, "gap_after_ms": 1000},
            {"number": 3, "title": "Last", "narration_id": "c", "start_ms": 31_000, "gap_after_ms": 0},
        ]}
        self.scenes = [
            {"role": "story_opening", "narration_id": "a", "start_ms": 0, "end_ms": 5000, "duration_ms": 5000},
            {"role": "memory_detail", "narration_id": "a", "start_ms": 5000, "end_ms": 15_000, "duration_ms": 10_000},
        ]
        self.bookmarks = rehearsal.bookmarks_for(self.manifest, self.scenes)

    def test_bookmarks_derive_from_approved_join_clock(self):
        self.assertEqual(self.bookmarks["rehearsal_scene"]["seek_ms"], 1000)
        self.assertEqual(self.bookmarks["rehearsal_scene"]["join_ms"], 5000)
        self.assertEqual(self.bookmarks["rehearsal_gap"]["seek_ms"], 12_000)
        self.assertEqual(self.bookmarks["rehearsal_gap"]["join_ms"], 16_000)
        self.assertEqual(self.bookmarks["rehearsal_loop"]["seek_ms"], 37_000)
        self.assertEqual(self.bookmarks["rehearsal_loop"]["join_ms"], 41_000)
        self.assertIn("3 to 1", self.bookmarks["rehearsal_loop"]["label"])

    def test_gap_preview_stops_only_after_the_new_story(self):
        window = self.bookmarks["rehearsal_gap"]
        state = {"last_ms": 12_000, "phase": "armed", "wrapped": False}
        step = lambda clock, play=True: runtime.rehearsal_clock_step(window, state, clock, play, True)
        self.assertFalse(step(12_000, False))
        for clock in range(13_000, 16_000, 1000):
            self.assertFalse(step(clock))
        self.assertEqual(state["phase"], "one-second story gap")
        for clock in range(16_000, 20_000, 1000):
            self.assertFalse(step(clock))
        self.assertTrue(step(20_000))
        self.assertEqual(state["offset_ms"], 4000)
        self.assertFalse(step(20_500))  # resume is not immediately paused again

    def test_wrap_counts_actual_rollover_without_guessing_from_seek(self):
        window = self.bookmarks["rehearsal_loop"]
        state = {"last_ms": 41_010, "phase": "approaching cue", "wrapped": False}
        self.assertFalse(runtime.rehearsal_clock_step(window, state, 0, True, True))
        self.assertTrue(state["wrapped"])
        self.assertEqual(state["offset_ms"], 0)
        for clock in range(1000, 4000, 1000):
            self.assertFalse(runtime.rehearsal_clock_step(window, state, clock, True, True))
        self.assertTrue(runtime.rehearsal_clock_step(window, state, 4000, True, True))
        state = {"last_ms": 37_000, "phase": "armed", "wrapped": False}
        self.assertFalse(runtime.rehearsal_clock_step(window, state, 0, True, True))
        self.assertFalse(state["wrapped"])
        self.assertEqual(state["phase"], "left window")
        state = {"last_ms": 41_000, "phase": "armed", "wrapped": False}
        self.assertFalse(runtime.rehearsal_clock_step(window, state, 0, True, False))
        self.assertEqual(state["phase"], "loop disabled")

    def test_output_metadata_never_treats_a_repeated_cook_stamp_as_new(self):
        state = {"last": None, "advances": 0, "after": 0}
        self.assertEqual(runtime.rehearsal_output_step(state, None, after_cue=False), "unobserved")
        runtime.rehearsal_output_step(state, 30, after_cue=False)
        runtime.rehearsal_output_step(state, 31, after_cue=False)
        runtime.rehearsal_output_step(state, 31, after_cue=True)
        runtime.rehearsal_output_step(state, 35, after_cue=True)
        self.assertEqual(state, {"last": 35, "advances": 2, "after": 1})

    def test_rehearsal_menu_dispatch_keeps_normal_navigation(self):
        original = '''
TOE_NAME = "what-we-carry-home-s01.toe"
def onValueChange(par, prev):
    normal(par.name)
def onPulse(par):
    normal(par.name)
'''
        text = Path(runtime.__file__).read_text(encoding="utf-8")
        code = rehearsal.rehearsal_callbacks(original, text, self.bookmarks)
        namespace = {"normal": Mock(), "_rig": lambda: ("owner", None)}
        exec(code, namespace)
        with patch.dict(namespace, arm_rehearsal=Mock(), cancel_rehearsal=Mock()):
            self.assertEqual(namespace["TOE_NAME"], rehearsal.REHEARSAL_TOE)
            par = SimpleNamespace(name="Storychoice", eval=lambda: "rehearsal_loop")
            namespace["onValueChange"](par, "story1")
            namespace["arm_rehearsal"].assert_called_once_with("rehearsal_loop")
            namespace["normal"].assert_not_called()
            par.eval = lambda: "story3"
            namespace["onValueChange"](par, "rehearsal_loop")
            namespace["onPulse"](SimpleNamespace(name="Nextstory"))
            self.assertEqual(namespace["cancel_rehearsal"].call_count, 2)
            self.assertEqual([c.args[0] for c in namespace["normal"].call_args_list], ["Storychoice", "Nextstory"])

    def test_menu_and_dry_run_do_not_require_a_fixed_nine_story_sampler(self):
        menu = ('772804879 Storychoice "Jump to Story" 1 1 0 0 1 1 1 2 0 "" "" Playlist 4097 '
                '3 story1 "One" story2 "Two" story3 "Three" 29\n')
        choices = archive.story_choices(self.manifest["stories"])
        choices += [(k, v["label"]) for k, v in self.bookmarks.items()]
        parsed = shlex.split(archive.replace_story_menu(menu, 3, choices))
        self.assertEqual(parsed[16], "6")
        self.assertEqual(parsed[17:-1:2], [k for k, v in choices])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, playlist = root / "sampler.toe", root / "playlist.json"
            pinned = {source: "a" * 64, playlist: "b" * 64}
            with patch.object(rehearsal, "source_sampler", return_value=(source, playlist, self.manifest,
                    {"balanced": {"scenes": self.scenes}}, pinned)):
                result = rehearsal.prepare(root, "approved", "rehearsal")
            self.assertEqual(result["local_files_written"], 0)
            self.assertEqual(list(root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
