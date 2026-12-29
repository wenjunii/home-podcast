"""Device-free regression tests. Never load a real TD session or real media."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import patch

from scripts import backup_41_exhibition as backup
from scripts import backup_41_sampler as sampler
from scripts.report_41_exhibition import records, summarize
from touchdesigner import exhibition_monitor as m


def header():
    return dict(event="start", elapsed=0, wall=0, format=m.FORMAT, approval=m.APPROVAL)


def sample(t, slot=0, cycle=0, **changes):
    data = dict(event="sample", elapsed=t, wall=t, playing=True, clock_playing=True, enabled=True, audio=True,
                clock_ms=t*1000, controller_ms=t*1000, local_ms=t*1000, remaining_ms=50000-t*1000,
                shuffle=True, cycle=cycle, slot=slot, lead=False, chapter=slot+1, history=slot+1,
                seed_generation=cycle, random=True, connected=True, prompt_layers=1,
                cooks=[t + 1, None], working_set_mib=1000+t)
    return {**data, **changes}


class MonitorTests(unittest.TestCase):
    def test_short_session_reports_clock_evidence_not_a_full_soak(self):
        end = dict(event="stop", reason="manual", elapsed=4, wall=4)
        result = summarize([header(), sample(0), sample(1, controller_ms=974),
                            sample(2, clock_playing=False), sample(3), end], 8)
        self.assertEqual(result["coverage"], "stopped_early")
        self.assertEqual(result["elapsed_seconds"], 4)
        self.assertEqual(result["observed_play_seconds"], 1)
        self.assertEqual(result["last_sample_age_seconds"], 5)
        self.assertEqual(result["clock_comparisons"], 3)
        self.assertEqual(result["max_clock_difference_ms"], 26)
        self.assertIn("play_state_mismatch", result["flags"])

    def test_timer_alone_is_not_playback_evidence(self):
        end = dict(event="stop", reason="limit", elapsed=28800, wall=28800)
        result = summarize([header(), end], 28801)
        self.assertEqual(result["coverage"], "timer_elapsed")
        self.assertEqual(result["observed_play_seconds"], 0)
        self.assertIsNone(result["last_sample_age_seconds"])
        self.assertIsNone(result["max_clock_difference_ms"])
        self.assertIn("missing_samples", result["flags"])

    def test_stalled_clock_and_top_report_once(self):
        frames = [sample(i, clock_ms=0, controller_ms=0, cooks=[1, None]) for i in range(45)]
        result = summarize([header(), *frames], 45)
        self.assertEqual(result["flags"]["clock_stalled"], {"first_at_seconds": 10, "occurrences": 1})
        self.assertEqual(result["flags"]["no_output_cook_observed"]["first_at_seconds"], 30)
        self.assertEqual(result["td_working_set_mib"]["peak"], 1044)

    def test_pauses_do_not_trigger_stall_alerts(self):
        frames = [sample(i, playing=False, clock_playing=False, cooks=[None, None]) for i in range(60)]
        result = summarize([header(), *frames], 61)
        self.assertFalse(result["flags"])
        self.assertEqual(result["observed_play_seconds"], 0)

    def test_shuffled_wrap_with_preroll(self):
        frames = [header()]
        for t in range(135 * 5 + 1):
            slot, offset = divmod(t, 5)
            frames.append(sample(t, slot % 135, slot // 135, lead=offset == 4, local_ms=offset*1000,
                                 remaining_ms=(5-offset)*1000))
        result = summarize(frames, 675)
        self.assertFalse(result["flags"])
        self.assertEqual(result["complete_orders_observed"], 1)
        self.assertEqual(result["story_changes"], 134)
        self.assertEqual(result["loop_changes"], 1)
        frames[-1]["seed_generation"] = 0
        for frame in frames[61:66]:  # All samples for slot 12, not just a separator.
            frame["history"] = 2
        result = summarize(frames, 675)
        self.assertIn("seed_not_advanced", result["flags"])
        self.assertIn("repeat_in_order", result["flags"])
        self.assertEqual(result["complete_orders_observed"], 0)

    def test_bad_connection_and_manual_jump_dont_pass_for_a_loop(self):
        report = summarize([header(), sample(0), sample(1, 134, connected=False, controller_ms=None),
                            sample(4, 0, 1), sample(50, 1, 1)], 60)
        self.assertEqual(report["complete_orders_observed"], 0)
        for key in ("order_change", "adapter_unavailable", "controller_lag", "missing_samples"):
            self.assertIn(key, report["flags"])

    def test_interrupted_final_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.jsonl"
            path.write_text(json.dumps(header()) + "\n" + json.dumps(sample(0)) + '\n{"event":', encoding="utf-8")
            report = summarize(records(path), 19)
            self.assertEqual(report["state"], "stale_or_interrupted")
            self.assertEqual(report["samples"], 1)
            self.assertEqual(path.read_text(encoding="utf-8")[-1], ":")

    def test_wrong_build_or_project_rejected_before_operator_access(self):
        for build, toe in [("other", m.TOE), ("2025.32820", "podcast.41.toe")]:
            with self.assertRaises(ValueError):
                m.guard(NS(build=build), NS(name=toe, folder=m.EDITION), self.fail)

    def test_bounded_single_session_stops_without_touching_player(self):
        queue = []

        class Operators:
            TDResources = "reference"

            def __call__(self, name):
                return name

        def run(code, callback, **options):
            self.assertEqual(code, "args[0]()")
            self.assertTrue(options["wallTime"])
            self.assertEqual(options["delayMilliSeconds"], 1000)
            queue.append(callback)

        with tempfile.TemporaryDirectory() as tmp, patch.object(m, "LOGS", Path(tmp)), \
                patch.object(m, "verify_files"), patch.object(m, "guard", return_value=(None, None, None)), \
                patch.object(m, "observe", return_value={"clock_ms": 100}), patch("builtins.print"):
            session = m.start(None, None, Operators(), run)
            try:
                with self.assertRaises(ValueError):
                    m.start(None, None, Operators(), run)
                self.assertEqual(len(queue), 1)
                with patch.object(m, "HOURS", 0):
                    queue.pop()()
                self.assertFalse(session.active)
                self.assertFalse(queue)
                self.assertEqual(list(records(session.path))[-1]["reason"], "limit")
            finally:
                session.stop()


class LayerTests(unittest.TestCase):
    def test_saved_manifest_digest_checked_before_reading_any_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "manifest.json").write_bytes(b"not a trusted manifest")
            with self.assertRaisesRegex(ValueError, "saved digest"):
                backup.verify(folder, folder, manifest_sha="0" * 64)
            with self.assertRaisesRegex(sampler.h.HandoffError, "saved digest"):
                sampler.verify(folder, manifest_sha="0" * 64)

    def test_untrusted_parent_and_wrong_approval_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "backup-manifest.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "original approved"):
                backup.parent_files(base)
            for name in backup.PAYLOAD:
                dest = base / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "live approval"):
                backup.inventory(base, {}, "wrong")

    def test_layer_never_duplicates_wav_or_copies_live_state(self):
        self.assertEqual(len(backup.PAYLOAD), 8)
        self.assertFalse(any(p.endswith(".wav") or "/runtime/" in p for p in backup.PAYLOAD))
        self.assertIn(backup.MARKER, backup.PAYLOAD)
