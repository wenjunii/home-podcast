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

    def test_deferred_series_replays_draft_but_keeps_it_out_of_merged_patches(self):
        parent = self.reviewed[-1].merged
        builds = []
        for number in range(29, 35):
            entry = self.add_reviewed_patch(number, parent)
            builds.append(entry)
            parent = entry.merged
        old, *merged, draft = builds
        held = replace(draft, filename=draft.filename + ".hold")
        self.write("README.md", "Preserve this sender-only note.\n")
        before = self.git("status", "--porcelain")
        index_before = (self.root / ".git" / "index").read_bytes()
        with patch.multiple(handoff, DEFERRED_PREREQUISITES=(*self.reviewed, old),
                            DEFERRED_PATCHES=tuple(merged), PR34_CANDIDATE=held):
            with patch.object(handoff, "PR34_CANDIDATE", replace(held, sha256="0" * 64)):
                with self.assertRaisesRegex(preflight.PreparationError, "pinned reviewed bytes"):
                    handoff.prepare(self.root, "fixture-deferred", series="30-34", apply=True)
            self.assertFalse((self.root / "work").exists())
            preview = handoff.prepare(self.root, "fixture-deferred", series="30-34")
            self.assertEqual(preview["local_files_written"], 0)
            self.assertFalse((self.root / "work").exists())
            result = handoff.prepare(self.root, "fixture-deferred", series="30-34", apply=True)

        self.assertEqual(result["format"], handoff.DEFERRED_FORMAT)
        self.assertEqual(result["base"], old.merged)
        self.assertEqual(result["target"], merged[-1].merged)
        self.assertEqual([rec["pull_request"] for rec in result["patches"]], [30, 31, 32, 33])
        self.assertEqual([rec["expected_tree"] for rec in result["patches"]], self.trees[4:-1])
        candidate = result["held_candidate"]
        self.assertEqual(candidate["candidate_commit"], draft.merged)
        self.assertEqual(candidate["base"], merged[-1].merged)
        self.assertEqual(candidate["expected_tree"], self.trees[-1])
        self.assertNotIn("merged_commit", candidate)
        self.assertFalse(candidate["may_apply"])
        self.assertEqual(candidate["file"], held.filename)
        self.assertTrue(result["transfer_requires_fresh_user_authorization"])
        self.assertEqual([rec["pull_request"] for rec in result["optional_prerequisites"]["patches"]],
                         [26, 27, 28, 29])
        self.assertEqual(result["manifest_sha256"], preview["manifest_sha256"])

        output = self.root / result["bundle"]
        ready = {patch.filename for patch in merged}
        self.assertEqual({file.name for file in output.glob("*.patch")}, ready)
        self.assertEqual({file.name for file in output.iterdir()},
                         ready | {held.filename, handoff.MANIFEST_NAME, handoff.NOTE_NAME})
        self.assertEqual((output / held.filename).read_bytes(), self.patches[draft.filename])
        rec = json.loads((output / handoff.MANIFEST_NAME).read_bytes())
        self.assertEqual(rec["held_candidate"], candidate)
        guide = (output / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(b"Do not stage the held file", guide)
        self.assertTrue(result["candidate_release_requires_matching_merged_parent_and_tree"])
        self.assertFalse(result["receiver_contacted"])
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index_before)

    def test_library_series_uses_merged_34_and_rejects_a_held_entry(self):
        merged = handoff.LIBRARY_PATCHES
        self.assertEqual([r.pr for r in merged], list(range(31, 37)))
        self.assertEqual(merged[3].merged, "441dd463f5bcb728242bb598b0ddd5c3e3d35f0c")
        self.assertNotEqual(merged[3].merged, handoff.PR34_CANDIDATE.merged)
        self.assertEqual(merged[3].sha256, handoff.PR34_CANDIDATE.sha256)
        self.assertTrue(handoff.PR34_CANDIDATE.filename.endswith(".patch.hold"))
        self.assertEqual(merged[-1].merged, "775cfc48c4c4669ecaa075712ae064dc8a4f14e3")
        wrong = (*merged[:3], handoff.PR34_CANDIDATE, *merged[4:])
        with patch.object(handoff, "LIBRARY_PATCHES", wrong):
            with self.assertRaisesRegex(preflight.PreparationError, "six merged patches"):
                handoff.prepare(self.root, "bad-hold", series="31-36", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_library_series_preview_and_export_do_not_need_old_bundles(self):
        history = list(self.reviewed)
        for pr in range(29, 37):
            history.append(self.add_reviewed_patch(pr, history[-1].merged))
        prefix, selection = tuple(history[:5]), tuple(history[5:])
        self.write("README.md", "Sender-only change.\n")
        index_before = (self.root / ".git" / "index").read_bytes()
        with patch.multiple(handoff, LIBRARY_PREREQUISITES=prefix, LIBRARY_PATCHES=selection):
            preview = handoff.prepare(self.root, "library", series="31-36")
            self.assertEqual(preview["local_files_written"], 0)
            self.assertFalse((self.root / "work").exists())
            result = handoff.prepare(self.root, "library", series="31-36", apply=True)
            with self.assertRaisesRegex(preflight.PreparationError, "already exists"):
                handoff.prepare(self.root, "library", series="31-36", apply=True)

        self.assertEqual(result["manifest_sha256"], preview["manifest_sha256"])
        self.assertEqual(result["base"], prefix[-1].merged)
        self.assertEqual(result["target"], selection[-1].merged)
        self.assertEqual(result["local_files_written"], 8)
        self.assertEqual(result["network_calls"], 0)
        self.assertFalse(result["receiver_contacted"])
        self.assertTrue(result["transfer_requires_fresh_user_authorization"])
        self.assertNotIn("held_candidate", result)
        self.assertEqual([r["expected_tree"] for r in result["patches"]], self.trees[5:])
        earlier = result["optional_prerequisites"]
        self.assertTrue(earlier["not_included"])
        self.assertEqual([r["pull_request"] for r in earlier["patches"]], [26, 27, 28, 29, 30])
        self.assertEqual([r["separate_bundle"] for r in earlier["patches"]],
                         ["5090-pr26-through-28-v1"] * 3 + ["5090-pr29-through-32-v1"] * 2)

        output = self.root / result["bundle"]
        self.assertEqual({p.name for p in output.iterdir()},
                         {handoff.NOTE_NAME, handoff.MANIFEST_NAME, *(p.filename for p in selection)})
        for entry in selection:
            self.assertEqual((output / entry.filename).read_bytes(), self.patches[entry.filename])
        guide = (output / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(b"Leave the earlier .patch.hold file alone", guide)
        self.assertIn(b"#36 only", guide)
        self.assertIn(b"Do not stack overlapping bundles", guide)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index_before)
        self.assertEqual((self.root / "README.md").read_bytes(), b"Sender-only change.\n")

    def test_astra_series_requires_a_separate_held_draft(self):
        candidate = handoff.PR38_CANDIDATE
        for changes in (
            {"PR38_CANDIDATE": replace(candidate, filename="07-pr38.patch")},
            {"ASTRA_PATCHES": (*handoff.ASTRA_PATCHES[:-1], candidate)},
        ):
            with patch.multiple(handoff, **changes), self.assertRaises(preflight.PreparationError):
                handoff.prepare(self.root, "unsafe", series="32-38", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_astra_extra_paths_require_exact_held_blobs(self):
        name = ".codex/config.toml"
        self.write(name, 'model = "other"\n')
        changed = self.commit("Unapproved defaults")
        with self.assertRaises(preflight.PreparationError):
            handoff.verify_changed_blobs(self.root, changed, [name])
        for field in ("PR38_CANDIDATE", "PR38_MERGED"):
            reviewed = replace(getattr(handoff, field), merged=changed)
            with patch.object(handoff, field, reviewed):
                for path in (name, ".gitignore"):
                    with self.subTest(field=field, path=path), self.assertRaisesRegex(
                            preflight.PreparationError, "Unreviewed PR #38 settings"):
                        handoff.verify_changed_blobs(self.root, changed, [path])

    def test_astra_series_rehearses_the_candidate_but_ends_at_37(self):
        history = list(self.reviewed)
        for pr in range(29, 38):
            history.append(self.add_reviewed_patch(pr, history[-1].merged))
        name = ".codex/config.toml"
        self.write(name, 'model = "gpt-6.3-astra"\nmodel_reasoning_effort = "xhigh"\n')
        head = self.commit("Reviewed defaults")
        data = self.git("diff", *preflight.DIFF_OPTIONS, history[-1].merged, head, "--")
        draft = replace(handoff.PR38_CANDIDATE, merged=head, changes=(("A", name),),
                        sha256=hashlib.sha256(data).hexdigest())
        self.write(name, "# Local settings must not be read into the patch.\n")
        index = self.root / ".git" / "index"
        before = index.read_bytes()
        with patch.multiple(handoff, ASTRA_PREREQUISITES=tuple(history[:6]),
                            ASTRA_PATCHES=tuple(history[6:]), PR38_CANDIDATE=draft):
            preview = handoff.prepare(self.root, "astra", series="32-38")
            self.assertFalse((self.root / "work").exists())
            self.assertEqual(preview["local_files_written"], 0)
            result = handoff.prepare(self.root, "astra", series="32-38", apply=True)
            with self.assertRaisesRegex(preflight.PreparationError, "already exists"):
                handoff.prepare(self.root, "astra", series="32-38", apply=True)

        self.assertEqual(before, index.read_bytes())
        self.assertEqual(preview["manifest_sha256"], result["manifest_sha256"])
        self.assertEqual(result["target"], history[-1].merged)
        self.assertEqual(result["merged_through"], 37)
        self.assertEqual([r["pull_request"] for r in result["patches"]], list(range(32, 38)))
        self.assertEqual(result["optional_prerequisites"]["range"], "26-31")
        self.assertEqual(result["verification"]["code_blobs_scanned"], 13)
        self.assertFalse(result["receiver_contacted"])
        self.assertEqual(result["network_calls"], 0)
        held = result["held_candidate"]
        self.assertNotIn("merged_commit", held)
        self.assertFalse(held["may_apply"])
        self.assertEqual(held["candidate_commit"], head)
        self.assertTrue(held["file"].endswith(".patch.hold"))
        output = self.root / result["bundle"]
        self.assertEqual({f.name for f in output.iterdir()}, {
            *(r.filename for r in history[6:]), draft.filename, handoff.NOTE_NAME, handoff.MANIFEST_NAME,
        })
        self.assertEqual((output / held["file"]).read_bytes(), data)
        guide = (output / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(b"Keep #38 held", guide)

    def test_merged_astra_rejects_even_a_renamed_draft(self):
        series = handoff.ASTRA_MERGED_PATCHES
        self.assertEqual(series[-2].merged, "8dde54e71cf3b3b8d6a661714626b24f9592d261")
        self.assertEqual(series[-1].merged, "76f340c19170fa32d7c3f866055d3504370d1b38")
        renamed = replace(handoff.PR38_CANDIDATE, filename=series[-2].filename)
        self.assertEqual(renamed.sha256, series[-2].sha256)
        for draft in (handoff.PR38_CANDIDATE, renamed):
            with patch.object(handoff, "ASTRA_MERGED_PATCHES", (*series[:-2], draft, series[-1])):
                with self.assertRaisesRegex(preflight.PreparationError, "eight merged patches"):
                    handoff.prepare(self.root, "wrong-head", series="32-39", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_merged_astra_uses_only_merged_history_and_committed_settings(self):
        history = list(self.reviewed)
        for pr in range(29, 38):
            history.append(self.add_reviewed_patch(pr, history[-1].merged))
        name = ".codex/config.toml"
        self.write(name, 'model = "gpt-6.3-astra"\nmodel_reasoning_effort = "xhigh"\n')
        head = self.commit("Merged defaults")
        data = self.git("diff", *preflight.DIFF_OPTIONS, history[-1].merged, head, "--")
        merged = replace(handoff.PR38_MERGED, merged=head, changes=(("A", name),),
                         sha256=hashlib.sha256(data).hexdigest())
        last = self.add_reviewed_patch(39, head)
        selected = (*history[6:], merged, last)
        self.write(name, "# Uncommitted local override.\n")
        index = self.root / ".git" / "index"
        before = index.read_bytes()
        with patch.multiple(handoff, ASTRA_PREREQUISITES=tuple(history[:6]),
                            PR38_MERGED=merged, ASTRA_MERGED_PATCHES=selected):
            result = handoff.prepare(self.root, "merged", series="32-39", apply=True)
        self.assertEqual(index.read_bytes(), before)
        self.assertEqual(result["base"], history[5].merged)
        self.assertEqual(result["target"], last.merged)
        self.assertEqual([r["pull_request"] for r in result["patches"]], list(range(32, 40)))
        self.assertEqual(result["patches"][-1]["base"], head)
        self.assertNotIn("held_candidate", result)
        self.assertEqual(result["optional_prerequisites"]["range"], "26-31")
        self.assertTrue(result["optional_prerequisites"]["not_included"])
        self.assertEqual(result["verification"]["code_blobs_scanned"], 15)
        self.assertEqual(result["network_calls"], 0)
        self.assertFalse(result["receiver_contacted"])
        self.assertTrue(result["transfer_requires_fresh_user_authorization"])
        output = self.root / result["bundle"]
        self.assertEqual({f.name for f in output.iterdir()}, {
            *(r.filename for r in selected), handoff.NOTE_NAME, handoff.MANIFEST_NAME,
        })
        self.assertEqual((output / merged.filename).read_bytes(), data)
        guide = (output / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(f"| #38 | `{head}` | #39 only |".encode(), guide)
        self.assertIn(f"| #39 | `{last.merged}` | None |".encode(), guide)

    def test_exhibition_rejects_a_draft_38_or_unheld_41(self):
        series = handoff.EXHIBITION_PATCHES
        candidate = handoff.PR41_CANDIDATE
        self.assertEqual(series[-1].merged, "2a8a0a7ff74eee0e54b65ae75cd6ee4298996d0c")
        self.assertEqual(candidate.merged, "19c2ea9cbc77b98e112496adee0c2af6a580a9eb")
        draft = replace(handoff.PR38_CANDIDATE, filename=series[4].filename)
        for changes in (
            {"EXHIBITION_PATCHES": (*series[:4], draft, *series[5:])},
            {"PR41_CANDIDATE": replace(candidate, filename="08-pr41.patch")},
            {"EXHIBITION_PATCHES": (*series[:-1], candidate)},
        ):
            with patch.multiple(handoff, **changes), self.assertRaises(preflight.PreparationError):
                handoff.prepare(self.root, "unsafe", series="34-41", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_exhibition_stops_at_40_and_replays_41_only_as_a_hold(self):
        history = list(self.reviewed)
        for pr in range(29, 42):
            history.append(self.add_reviewed_patch(pr, history[-1].merged))
        candidate = replace(history[-1], filename="08-pr41.patch.hold")
        self.write("README.md", "Local only.\n")
        index = self.root / ".git" / "index"
        before = index.read_bytes()
        with patch.multiple(handoff, EXHIBITION_PREREQUISITES=tuple(history[:8]),
                            EXHIBITION_PATCHES=tuple(history[8:-1]), PR38_MERGED=history[12],
                            PR41_CANDIDATE=candidate):
            preview = handoff.prepare(self.root, "exhibition", series="34-41")
            self.assertEqual(preview["local_files_written"], 0)
            self.assertFalse((self.root / "work").exists())
            result = handoff.prepare(self.root, "exhibition", series="34-41", apply=True)
            with self.assertRaisesRegex(preflight.PreparationError, "already exists"):
                handoff.prepare(self.root, "exhibition", series="34-41", apply=True)
        self.assertEqual(before, index.read_bytes())
        self.assertEqual(result["manifest_sha256"], preview["manifest_sha256"])
        self.assertEqual(result["merged_through"], 40)
        self.assertEqual(result["target"], history[-2].merged)
        self.assertEqual(result["base"], history[7].merged)
        self.assertEqual([r["pull_request"] for r in result["patches"]], list(range(34, 41)))
        self.assertEqual(result["optional_prerequisites"]["range"], "26-33")
        prereqs = result["optional_prerequisites"]["patches"]
        self.assertEqual(prereqs[-2]["separate_bundle"], "5090-pr29-through-32-v1")
        self.assertEqual(prereqs[-1]["separate_bundle"], "5090-pr31-through-36-v1")
        self.assertFalse(result["receiver_contacted"])
        self.assertEqual(result["network_calls"], 0)
        self.assertTrue(result["transfer_requires_fresh_user_authorization"])
        held = result["held_candidate"]
        self.assertEqual(held["status"], "hold_open_unmerged")
        self.assertFalse(held["may_apply"])
        self.assertNotIn("merged_commit", held)
        self.assertEqual(held["candidate_commit"], candidate.merged)
        self.assertEqual(held["expected_tree"], self.trees[-1])
        target = self.root / result["bundle"]
        for i, row in enumerate([*result["patches"], held], 1):
            original = history[i + 7]
            self.assertTrue(row["file"].startswith(f"{i:02d}-pr{original.pr}."))
            self.assertEqual((target / row["file"]).read_bytes(), self.patches[original.filename])
        self.assertEqual(len(list(target.glob("*.patch"))), 7)
        self.assertEqual(held["file"], candidate.filename)
        guide = (target / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(b"Never rename, apply or stage", guide)
        self.assertIn(f"| #40 | {result['target']} | None |".encode(), guide)

    def test_merged_exhibition_rejects_candidates_even_with_ordinary_filenames(self):
        patches = handoff.EXHIBITION_MERGED_PATCHES
        self.assertEqual(patches[-1].merged, "127c7ff900f6c03fab66fc7a92511d09e7c56b07")
        for slot, draft in ((4, handoff.PR38_CANDIDATE), (7, handoff.PR41_CANDIDATE)):
            self.assertEqual(patches[slot].sha256, draft.sha256)
            self.assertNotEqual(patches[slot].merged, draft.merged)
            for wrong in (draft, replace(draft, filename=patches[slot].filename)):
                selection = (*patches[:slot], wrong, *patches[slot + 1:])
                with self.subTest(pr=draft.pr, name=wrong.filename), patch.object(
                        handoff, "EXHIBITION_MERGED_PATCHES", selection):
                    with self.assertRaisesRegex(preflight.PreparationError, "actual #38 and #41"):
                        handoff.prepare(self.root, "unsafe", series="34-41-merged", apply=True)
        self.assertFalse((self.root / "work").exists())

    def test_merged_exhibition_needs_only_merged_history(self):
        history = list(self.reviewed)
        for pr in range(29, 42):
            history.append(self.add_reviewed_patch(pr, history[-1].merged))
        # This repository has no draft objects, prior bundles or #42 commit.
        self.write("README.md", "Uncommitted sender notes.\n")
        index = self.root / ".git" / "index"
        before = index.read_bytes()
        with patch.multiple(handoff, EXHIBITION_PREREQUISITES=tuple(history[:8]),
                            EXHIBITION_MERGED_PATCHES=tuple(history[8:]),
                            PR38_MERGED=history[12], PR41_MERGED=history[-1]):
            preview = handoff.prepare(self.root, "final", series="34-41-merged")
            self.assertFalse((self.root / "work").exists())
            result = handoff.prepare(self.root, "final", series="34-41-merged", apply=True)
            with self.assertRaisesRegex(preflight.PreparationError, "already exists"):
                handoff.prepare(self.root, "final", series="34-41-merged", apply=True)

        self.assertEqual(before, index.read_bytes())
        self.assertEqual(preview["manifest_sha256"], result["manifest_sha256"])
        self.assertEqual(result["format"], handoff.FORMAT)
        self.assertEqual(result["series"], "34-41")
        self.assertEqual(result["base"], history[7].merged)
        self.assertEqual(result["target"], history[-1].merged)
        self.assertNotIn("held_candidate", result)
        self.assertEqual(result["optional_prerequisites"]["range"], "26-33")
        self.assertEqual(result["optional_prerequisites"]["patches"][-1]["separate_bundle"],
                         "5090-pr31-through-36-v1")
        self.assertEqual(result["network_calls"], 0)
        self.assertFalse(result["receiver_contacted"])
        self.assertTrue(result["transfer_requires_fresh_user_authorization"])
        output = self.root / result["bundle"]
        self.assertEqual([r["pull_request"] for r in result["patches"]], list(range(34, 42)))
        self.assertEqual(len(list(output.iterdir())), 10)
        for i, (record, original) in enumerate(zip(result["patches"], history[8:]), 1):
            self.assertEqual(record["file"], f"{i:02d}-pr{original.pr}.patch")
            self.assertEqual((output / record["file"]).read_bytes(), self.patches[original.filename])
        guide = (output / handoff.NOTE_NAME).read_bytes()
        self.assertEqual(hashlib.sha256(guide).hexdigest(), result["guide_sha256"])
        self.assertIn(f"| #40 | {history[-2].merged} | #41 only |".encode(), guide)
        self.assertIn(f"| #41 | {history[-1].merged} | None |".encode(), guide)
        self.assertIn(f"| #42 | {handoff.PR42_COMMIT} | None |".encode(), guide)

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
