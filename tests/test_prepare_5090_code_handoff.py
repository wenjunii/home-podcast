from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from scripts import prepare_5090_code_handoff as handoff
from scripts import prepare_5090_preflight_handoff as preflight


@unittest.skipUnless(shutil.which("git"), "Git executable required")
class CodeHandoffTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.git("init", "-q")
        self.write(".gitignore", "work/\n")
        self.write("README.md", "Base docs.\n")
        base = self.commit("Base")
        self.patches = {}
        self.trees = []
        reviewed = []
        parent = base
        for index, pr in enumerate((26, 27, 28), 1):
            name = f"scripts/change_{pr}.py"
            self.write(name, f"# Approved fixture {pr}\n")
            self.write("README.md", f"Reviewed through {pr}.\n")
            result = self.commit(f"Reviewed update {pr}")
            data = self.git("diff", *preflight.DIFF_OPTIONS, parent, result, "--")
            filename = f"{index:02d}-pr{pr}.patch"
            reviewed.append(handoff.ReviewedPatch(
                pr, result, filename, hashlib.sha256(data).hexdigest(),
                (("M", "README.md"), ("A", name)),
            ))
            self.patches[filename] = data
            self.trees.append(self.git("rev-parse", result + "^{tree}").decode("ascii").strip())
            parent = result
        self.reviewed = tuple(reviewed)
        bindings = patch.multiple(handoff, BASE=base, REVIEWED_PATCHES=self.reviewed)
        bindings.start()
        self.addCleanup(bindings.stop)

    def git(self, *args):
        return preflight.local_git(self.root, *args)

    def write(self, filename, text):
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def commit(self, message):
        self.git("add", "-A")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", message)
        return self.git("rev-parse", "HEAD").decode("ascii").strip()

    def test_preview_checks_all_trees_without_touching_worktree_or_indexes(self):
        self.write("README.md", "Staged sender-only notes.\n")
        self.git("add", "--", "README.md")
        self.write("README.md", "Unstaged sender-only notes.\n")
        before = self.git("status", "--porcelain")
        index = self.root / ".git" / "index"
        index_before = index.read_bytes()
        unrelated = self.root / ".git" / "unrelated.index"
        unrelated.write_bytes(b"Do not touch this index.")
        with patch.dict(os.environ, {"GIT_INDEX_FILE": str(unrelated)}):
            result = handoff.prepare(self.root, "fixture-preview")
        self.assertFalse(result["apply"])
        self.assertEqual(result["local_files_written"], 0)
        self.assertEqual(result["network_calls"], 0)
        self.assertFalse(result["receiver_contacted"])
        self.assertEqual(result["unique_paths"], 4)
        self.assertEqual([p["expected_tree"] for p in result["patches"]], self.trees)
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual(index.read_bytes(), index_before)
        self.assertEqual(unrelated.read_bytes(), b"Do not touch this index.")
        self.assertFalse((self.root / "work").exists())

    def test_apply_preserves_exact_patch_bytes_and_refuses_overwrite(self):
        result = handoff.prepare(self.root, "fixture-bundle", apply=True)
        target = self.root / result["bundle"]
        payload = {item.name: item.read_bytes() for item in target.iterdir()}
        self.assertEqual(set(payload), {*self.patches, handoff.NOTE_NAME, handoff.MANIFEST_NAME})
        self.assertEqual(result["local_files_written"], 5)
        for filename, data in self.patches.items():
            self.assertEqual(payload[filename], data)
        receipt = payload[handoff.MANIFEST_NAME]
        self.assertEqual(result["manifest_sha256"], hashlib.sha256(receipt).hexdigest())
        self.assertEqual(json.loads(receipt)["patches"], result["patches"])
        guide = payload[handoff.NOTE_NAME].decode("utf-8")
        for expected in ("Wait for the user", "podcast.5090.26.toe",
                         "touchdesigner.verify_5090_audio_overlay", "separate clean review worktree"):
            self.assertIn(expected, guide)
        self.assertEqual(self.git("status", "--porcelain"), b"")
        with self.assertRaisesRegex(preflight.PreparationError, "already exists"):
            handoff.prepare(self.root, "fixture-bundle", apply=True)
        self.assertEqual({item.name: item.read_bytes() for item in target.iterdir()}, payload)

    def test_scope_or_digest_mismatch_fails_before_creating_output(self):
        first, *rest = self.reviewed
        for changed, message in (
            (replace(first, sha256="0" * 64), "pinned reviewed bytes"),
            (replace(first, changes=first.changes[:1]), "unexpected changed paths"),
        ):
            with self.subTest(message=message):
                with (patch.object(handoff, "REVIEWED_PATCHES", (changed, *rest)),
                      self.assertRaisesRegex(preflight.PreparationError, message)):
                    handoff.prepare(self.root, "invalid-patch", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_replay_mismatch_fails_before_creating_output(self):
        payloads = handoff.checked_patches(self.root)
        payloads[0][0]["expected_tree"] = "0" * 40
        with (patch.object(handoff, "checked_patches", return_value=payloads),
              self.assertRaisesRegex(preflight.PreparationError, "did not reproduce")):
            handoff.prepare(self.root, "replay-mismatch", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_invalid_label_and_nonignored_output_fail_closed(self):
        with self.assertRaisesRegex(preflight.PreparationError, "short, non-secret label"):
            handoff.prepare(self.root, "../unsafe", apply=True)
        self.write(".gitignore", "# No handoff output ignored.\n")
        with self.assertRaisesRegex(preflight.PreparationError, "ignored output path"):
            handoff.prepare(self.root, "would-be-visible", apply=True)
        self.assertFalse((self.root / "work").exists())


if __name__ == "__main__":
    unittest.main()
