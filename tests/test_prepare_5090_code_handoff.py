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
        for pr in (26, 27, 28):
            entry = self.add_reviewed_patch(pr, parent)
            reviewed.append(entry)
            parent = entry.merged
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

    def add_reviewed_patch(self, pr, parent, source=None):
        name = f"scripts/change_{pr}.py"
        self.write(name, source if source is not None else f"# Approved fixture {pr}\n")
        self.write("README.md", f"Reviewed through {pr}.\n")
        result = self.commit(f"Reviewed update {pr}")
        data = self.git("diff", *preflight.DIFF_OPTIONS, parent, result, "--")
        filename = f"{len(self.patches) + 1:02d}-pr{pr}.patch"
        self.patches[filename] = data
        self.trees.append(self.git("rev-parse", result + "^{tree}").decode("ascii").strip())
        return handoff.ReviewedPatch(
            pr, result, filename, hashlib.sha256(data).hexdigest(),
            (("M", "README.md"), ("A", name)),
        )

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

    def test_recent_series_checks_earlier_baselines_without_exporting_prerequisites(self):
        pr29 = self.add_reviewed_patch(29, self.reviewed[-1].merged, 'marker = b"GIT binary patch"\n')
        pr30 = self.add_reviewed_patch(30, pr29.merged)
        recent = (self.reviewed[-1], pr29, pr30)
        with patch.object(handoff, "RECENT_PATCHES", recent):
            result = handoff.prepare(self.root, "fixture-recent", series="28-30", apply=True)
        self.assertEqual(result["base"], self.reviewed[1].merged)
        self.assertEqual(result["target"], pr30.merged)
        self.assertEqual([item["pull_request"] for item in result["patches"]], [28, 29, 30])
        self.assertEqual([item["expected_tree"] for item in result["patches"]], self.trees[2:])
        older = result["optional_prerequisites"]
        self.assertEqual(older["series"], "26-28")
        self.assertEqual([item["pull_request"] for item in older["patches"]], [26, 27])
        self.assertEqual([item["expected_tree"] for item in older["patches"]], self.trees[:2])
        self.assertEqual(result["verification"]["prerequisite_replay"], "matched_each_merged_tree")
        self.assertEqual(result["verification"]["code_blobs_scanned"], 6)
        folder = self.root / result["bundle"]
        self.assertEqual({path.name for path in folder.iterdir()},
                         {handoff.NOTE_NAME, handoff.MANIFEST_NAME, *(pr.filename for pr in recent)})
        for pr in recent:
            self.assertEqual((folder / pr.filename).read_bytes(), self.patches[pr.filename])
        guide = (folder / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(b"do not apply #28 twice", guide)
        self.assertIn(self.reviewed[0].filename.encode(), guide)
        self.assertEqual(self.git("status", "--porcelain"), b"")

    def test_sampler_series_exports_four_patches_with_verified_earlier_baselines(self):
        parent = self.reviewed[-1].merged
        builds = []
        for number in (29, 30, 31, 32):
            entry = self.add_reviewed_patch(number, parent)
            builds.append(entry)
            parent = entry.merged
        with patch.object(handoff, "SAMPLER_PATCHES", tuple(builds)):
            result = handoff.prepare(self.root, "fixture-sampler", series="29-32", apply=True)

        self.assertEqual(result["base"], self.reviewed[-1].merged)
        self.assertEqual(result["target"], builds[-1].merged)
        self.assertEqual([row["pull_request"] for row in result["patches"]], [29, 30, 31, 32])
        self.assertEqual([row["expected_tree"] for row in result["patches"]], self.trees[3:])
        prerequisites = result["optional_prerequisites"]
        self.assertEqual(prerequisites["series"], "26-28")
        self.assertEqual([row["pull_request"] for row in prerequisites["patches"]], [26, 27, 28])
        self.assertEqual([row["expected_tree"] for row in prerequisites["patches"]], self.trees[:3])
        self.assertEqual(result["verification"]["prerequisite_replay"], "matched_each_merged_tree")
        self.assertEqual(result["local_files_written"], 6)
        self.assertEqual(result["network_calls"], 0)
        self.assertFalse(result["receiver_contacted"])
        folder = self.root / result["bundle"]
        self.assertEqual({path.name for path in folder.iterdir()},
                         {handoff.NOTE_NAME, handoff.MANIFEST_NAME, *(item.filename for item in builds)})
        for item in builds:
            self.assertEqual((folder / item.filename).read_bytes(), self.patches[item.filename])
        guide = (folder / handoff.NOTE_NAME).read_text(encoding="utf-8")
        self.assertIn(f"| `{builds[1].merged}` | `{builds[2].filename}`, `{builds[3].filename}` |", guide)
        self.assertIn("do not apply #29 or #30 again", guide)
        self.assertIn("sampler builders in #32 are 3080-only", guide)
        self.assertEqual(self.git("status", "--porcelain"), b"")

    def test_real_binary_headers_are_rejected(self):
        for header in (b"GIT binary patch", b"Binary files a/file and b/file differ"):
            with self.subTest(header=header), self.assertRaisesRegex(preflight.PreparationError, "binary patch"):
                handoff.verify_patch_text(b"diff --git a/file b/file\n" + header + b"\n")

    def test_committed_blob_scan_checks_lines_omitted_from_diff(self):
        prefix = "sk" + "-" + "synthetic" * 4 + "\n" + "Unchanged fixture.\n" * 6
        self.write("README.md", prefix + "Before.\n")
        base = self.commit("Fixture with a synthetic credential-shaped string")
        self.write("README.md", prefix + "After.\n")
        head = self.commit("Change only the last line")
        data = self.git("diff", *preflight.DIFF_OPTIONS, base, head, "--", "README.md")
        handoff.verify_patch_text(data)
        item = handoff.ReviewedPatch(
            30, head, "fixture.patch", hashlib.sha256(data).hexdigest(), (("M", "README.md"),),
        )
        with self.assertRaisesRegex(preflight.PreparationError, "contents suppressed"):
            handoff.checked_patches(self.root, base=base, reviewed_patches=(item,))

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
