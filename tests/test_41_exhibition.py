"""Small, media-independent checks for the separate 3080 exhibition player."""
from pathlib import Path
import tempfile
import unittest

from home_podcast import private_handoff as h
from scripts import backup_41_sampler as backup, prepare_41_exhibition as build
from touchdesigner.exhibition_41 import Rotation


class ExhibitionTests(unittest.TestCase):
    def setUp(self):
        self.cards = [{"source": str(i), "themes": [str(i % 7), str(i % 3)]} for i in range(41)]
        self.cards.append(self.cards[8])
        self.q = Rotation(self.cards, seed=41)
        self.rows = [{"start_ms": i * 6000, "content_end_ms": i * 6000 + 5000,
                      "end_ms": (i + 1) * 6000} for i in range(len(self.cards))]

    def test_cooldown_and_alternation(self):
        q = self.q
        for _ in range(20):
            order = list(q.order)
            old = [self.cards[i]["source"] for i in order]
            self.assertEqual(len(old), len(set(old)))
            self.assertEqual(len(old), 41)
            for _ in order:
                q.advance(True)
            self.assertTrue(q.wrapped)
            self.assertEqual(set(order + q.order), set(range(42)))
            self.assertFalse(set(old[-12:]).intersection(self.cards[i]["source"] for i in q.order[:12]))
        self.assertEqual(q.cycle, 20)

    def test_fixed_order_stop_and_wrap(self):
        q = self.q
        q.reset(False, 41)
        self.assertEqual(q.order, list(range(42)))
        gap = self.rows[-1]["end_ms"] - 400
        self.assertEqual(q.tick(gap, self.rows, True, False), "stop")
        self.assertEqual(q.current, 41)
        self.assertIsNone(q.tick(gap, self.rows, True, True))
        self.assertEqual((q.current, q.outgoing, q.cycle), (0, 41, 1))
        self.assertTrue(q.lead)
        q.tick(1, self.rows, True, True)
        self.assertFalse(q.lead)

    def test_nonadjacent_seeks_and_pause(self):
        q = self.q
        for _ in range(2 * len(q.order)):
            current = q.current
            end = self.rows[current]["end_ms"]
            self.assertIsNone(q.tick(end - 501, self.rows, True, True))
            self.assertIsNone(q.tick(end - 480, self.rows, False, True))
            self.assertEqual(q.current, current)
            move = q.tick(end - 480, self.rows, True, True)
            start = self.rows[q.current]["start_ms"]
            destination = (start or self.rows[-1]["end_ms"]) - 480
            self.assertEqual(move if move is not None else end - 480, destination)
            self.assertTrue(q.lead)
            q.tick(destination + 50, self.rows, True, True)
            self.assertEqual(q.outgoing, current)
            self.assertTrue(q.lead)
            q.tick(start + 10, self.rows, True, True)
            self.assertFalse(q.lead)

    def test_manual_jumps_and_shuffle_keep_current(self):
        q = self.q
        for alt in [8, 41, 8]:
            q.choose(alt)
            self.assertEqual(q.current, alt)
            self.assertNotIn(49 - alt, q.order)
        q.choose(q.order[10])
        saved = q.order[:]
        q.reshuffle()
        self.assertEqual(saved[:11], q.order[:11])
        self.assertNotEqual(saved[11:], q.order[11:])
        self.assertEqual(len({self.cards[i]["source"] for i in q.order}), 41)
        q.reset(False, q.current)
        self.assertEqual(q.current, saved[10])

    def test_native_controls_are_added_once(self):
        template = ('?\n3 Loopplaylist "Loop" 1 1 "" "" Playlist 33\n'
                    '9 Nextstory "Next" 1 1 "" "" Playlist 31\n'
                    '4 Currentstory "Story" 1 1 "" "" Playlist 35\n'
                    '5 Abstractfadesec "Off" 1 1 "" "" Playlist 39\n?\n')
        updated = build.add_controls(template)
        self.assertIn('3 Exhibition "Exhibition Shuffle" 1 1 "" "" Playlist 40', updated)
        self.assertIn('9 Shuffleagain "Shuffle Remaining Stories"', updated)
        self.assertIn('4 Orderposition "Exhibition Position"', updated)
        with self.assertRaises(build.show.CheckError):
            build.add_controls(updated)

    def test_private_backup_detects_media_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = f"{backup.AUDIENCE}/test"
            files = {}
            for name in ("live-approval.json", "verification.json", "playlist.json", "test.toe", "test.wav"):
                path = root / "project" / directory / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"{}")
                files[directory + "/" + name] = h.sha(path)
            manifest = dict(format=backup.FORMAT, label="test", files=files)
            (root / "manifest.json").write_bytes(h.canonical(manifest))
            self.assertTrue(backup.verify(root, manifest)["verified"])
            path.write_bytes(b"modified")
            with self.assertRaises(h.HandoffError):
                backup.verify(root, manifest)
