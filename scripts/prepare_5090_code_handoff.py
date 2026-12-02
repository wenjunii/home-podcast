"""Prepare a pinned code handoff on the 3080 for later 5090 staging.

No fetch, receiver contact, native project changes or transfer. The preview
replays the patches in a disposable Git index and writes no checkpoint.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from home_podcast import private_handoff as private
from scripts import check_public_sync, prepare_5090_preflight_handoff as preflight

ROOT = Path(__file__).resolve().parents[1]
BASE = preflight.BASE
NOTE_NAME = preflight.NOTE_NAME
MANIFEST_NAME = "manifest.json"
FORMAT = "recovered-homes-5090-code-handoff-v1"
SERIES = ("26-28", "28-30", "29-32")
PR_SUMMARIES = {
    26: "3080-only .41 preflight",
    27: "preflight handoff helper",
    28: "edition-aware private working-state handoff",
    29: "repeatable code handoff helper",
    30: "private .41 story index and draft sampler builder",
    31: "repeatable #28–#30 code handoff",
    32: "private rehearsal and separate 3080-only sampler builders",
}


@dataclass(frozen=True)
class ReviewedPatch:
    pr: int
    merged: str
    filename: str
    sha256: str
    changes: tuple[tuple[str, str], ...]


# Use the commits actually merged into main, not the original PR heads.
# In particular, the original PR #27 branch predates the PR #26 merge.
REVIEWED_PATCHES = (
    ReviewedPatch(
        26, "78f4835512d525daccc4d275e3c463f4cacbda54",
        "01-pr26-3080-show-preflight.patch", preflight.PATCH_SHA256, preflight.CHANGES,
    ),
    ReviewedPatch(
        27, "882a7a4df7419b7c36e934d740704ac590f1fd83",
        "02-pr27-code-handoff-helper.patch",
        "5f4e8840ce7c745de43f1c65ad76118483e3ee719d22cde4018ec2e33146d1a4",
        (("M", "README.md"), ("A", "scripts/prepare_5090_preflight_handoff.py"),
         ("A", "tests/test_prepare_5090_preflight_handoff.py")),
    ),
    ReviewedPatch(
        28, "390f58e234b17bf3db29d30cf6e450f576700c35",
        "03-pr28-working-handoff-editions.patch",
        "0484c4cf2c095755cf54677755776083d4426d481c675808c90301dc096b9333",
        tuple(("M", name) for name in (
            "README.md", "docs/PC_HANDOFF.md", "docs/PORTABLE_SETUP.md",
            "home_podcast/private_handoff.py", "home_podcast/working_handoff.py",
            "scripts/prepare_working_handoff.py", "tests/test_show_41_handoff.py",
            "tests/test_working_handoff.py", "touchdesigner/rebind_show_41.py",
        )),
    ),
)


RECENT_PATCHES = (
    replace(REVIEWED_PATCHES[-1], filename="01-pr28-working-handoff-editions.patch"),
    ReviewedPatch(
        29, "6ec553ec4a63067efab8c3b0479c835298da5470",
        "02-pr29-repeatable-5090-code-handoff.patch",
        "a00ebcd2c632e3d8f652bfc44a1134d2e57d12f8c2d18392fc6ef89bd1d34a8f",
        (("M", "README.md"), ("M", "scripts/check_public_sync.py"),
         ("A", "scripts/prepare_5090_code_handoff.py"), ("M", "scripts/prepare_5090_preflight_handoff.py"),
         ("A", "tests/test_prepare_5090_code_handoff.py"), ("M", "tests/test_prepare_5090_preflight_handoff.py"),
         ("M", "tests/test_public_sync.py")),
    ),
    ReviewedPatch(
        30, "bc7536b9651d85a9a1b2226c01f7eeb0a96a3375",
        "03-pr30-41-story-index-sampler.patch",
        "bd19b1205452046b946d5a03e2e5dbfed868e74cd1809ad2e1d29f262381f01b",
        (("M", "README.md"), ("A", "scripts/build_41_story_index.py"),
         ("A", "tests/test_build_41_story_index.py")),
    ),
)


SAMPLER_PATCHES = (
    replace(RECENT_PATCHES[1], filename="01-pr29-repeatable-5090-code-handoff.patch"),
    replace(RECENT_PATCHES[2], filename="02-pr30-41-story-index-sampler.patch"),
    ReviewedPatch(
        31, "65f5f728100769c5e45d0a14b7342d29636ded7e",
        "03-pr31-repeatable-pr28-through-30.patch",
        "aed0422c2ce723cfab9b879ba3aea24dda41dacd59fcc1d2a30247196c21b2d7",
        (("M", "README.md"), ("M", "scripts/prepare_5090_code_handoff.py"),
         ("M", "tests/test_prepare_5090_code_handoff.py")),
    ),
    ReviewedPatch(
        32, "3b1d9c166b82aadbbc7e52799acb6c15f87222cb",
        "04-pr32-private-41-sampler-build.patch",
        "d895614b1a27ac4e9eae13379945827f41425b3d753b88d4a16059edaa258f20",
        (("M", "README.md"), ("A", "scripts/prepare_41_sampler_native.py"),
         ("A", "scripts/prepare_41_sampler_review.py"), ("A", "scripts/sampler_41_archive.py"),
         ("A", "scripts/sampler_41_assets.py"), ("A", "scripts/sampler_41_player.py"),
         ("A", "tests/test_prepare_41_sampler.py"), ("A", "touchdesigner/sampler_41_sequencer.py")),
    ),
)


def verify_patch_text(data):
    # Code can contain the literal marker; hunk lines have a +, - or space prefix.
    binary_header = any(line == b"GIT binary patch" or line.startswith(b"Binary files ")
                        for line in data.splitlines())
    preflight.require(not binary_header and b"\0" not in data and not private.SECRET.search(data),
                      "Unexpected credential pattern or binary patch; contents suppressed.")
    data.decode("utf-8", "strict")


def verify_changed_blobs(root, commit, paths):
    """Check complete changed files too, including lines absent from a patch."""
    entries = preflight.local_git(root, "ls-tree", "-z", "-l", commit, "--", *paths)
    seen = set()
    for row in entries.split(b"\0"):
        if not row:
            continue
        header, raw_name = row.split(b"\t", 1)
        mode, kind, oid, size = header.split()
        name = raw_name.decode("utf-8", "strict")
        preflight.require(name in paths and name not in seen and check_public_sync.allowed_path(name)
                          and Path(name).suffix in {".py", ".md"}
                          and mode in {b"100644", b"100755"} and kind == b"blob"
                          and size.isdigit() and int(size) <= 5 * 1024 * 1024,
                          "Unexpected non-source or oversized file in a reviewed commit.")
        data = preflight.local_git(root, "cat-file", "blob", oid.decode("ascii"))
        preflight.require(len(data) == int(size) and b"\0" not in data
                          and not check_public_sync.SECRET.search(data),
                          "Invalid source blob or credential-shaped content; contents suppressed.")
        data.decode("utf-8", "strict")
        seen.add(name)
    preflight.require(seen == set(paths), "The source blob audit did not cover all reviewed paths.")


def checked_patches(root, *, base=None, reviewed_patches=None):
    """Read only explicit, content-pinned merged commits, never working files."""
    base = BASE if base is None else base
    reviewed_patches = REVIEWED_PATCHES if reviewed_patches is None else reviewed_patches
    payloads = []
    for reviewed in reviewed_patches:
        result = reviewed.merged
        parents = preflight.local_git(root, "rev-list", "--parents", "-n", "1", result)
        preflight.require(parents.decode("ascii").split() == [result, base],
                          "The merged commits do not match the reviewed sequence.")
        expected = b"".join(
            f"{status}\0{name}\0".encode("ascii") for status, name in reviewed.changes
        )
        names = preflight.local_git(root, "diff", "--name-status", "--no-renames", "-z", base, result, "--")
        preflight.require(names == expected, "A reviewed commit has unexpected changed paths.")
        paths = [private.safe_name(name) for _, name in reviewed.changes]
        preflight.local_git(root, "diff", "--check", base, result, "--", *paths)
        data = preflight.local_git(root, "diff", *preflight.DIFF_OPTIONS, base, result, "--", *paths)
        verify_patch_text(data)
        digest = hashlib.sha256(data).hexdigest()
        preflight.require(digest == reviewed.sha256, "A patch differs from the pinned reviewed bytes.")
        verify_changed_blobs(root, result, paths)
        tree = preflight.local_git(root, "rev-parse", "--verify", result + "^{tree}")
        payloads.append(({
            "pull_request": reviewed.pr, "file": reviewed.filename, "base": base,
            "merged_commit": result, "expected_tree": tree.decode("ascii").strip(),
            "sha256": digest, "bytes": len(data), "paths": paths,
        }, data))
        base = result
    return payloads


def verify_replay(root, payloads, *, base=None):
    """Check the entire series without touching the live Git index or checkout."""
    with tempfile.TemporaryDirectory(prefix="recovered-homes-patch-replay-") as folder:
        index = Path(folder) / "handoff.index"
        preflight.local_git(root, "read-tree", BASE if base is None else base, index_path=index)
        for record, data in payloads:
            preflight.local_git(root, "apply", "--cached", "--check", "--whitespace=error", "-",
                                input_data=data, index_path=index)
            preflight.local_git(root, "apply", "--cached", "--whitespace=error", "-",
                                input_data=data, index_path=index)
            actual = preflight.local_git(root, "write-tree", index_path=index).decode("ascii").strip()
            preflight.require(actual == record["expected_tree"],
                              "Patch replay did not reproduce the merged tree.")


def handoff_note(manifest):
    patches = manifest["patches"]
    rows = [
        f"| `{record['base']}` | " + ", ".join(f"`{item['file']}`" for item in patches[i:]) + " |"
        for i, record in enumerate(patches)
    ]
    rows.append(f"| `{manifest['target']}` | Nothing to stage. |")
    table = "\n".join(rows)
    summary = ", ".join(f"#{record['pull_request']} ({PR_SUMMARIES[record['pull_request']]})"
                        for record in patches)
    prerequisites = manifest.get("optional_prerequisites")
    fallback = ""
    if prerequisites:
        older = prerequisites["patches"]
        start = patches[0]["pull_request"]
        rows = [
            f"- From `{record['base']}`, first stage "
            + ", ".join(f"`{item['file']}`" for item in older[i:]) + "."
            for i, record in enumerate(older)
        ]
        fallback = (
            "If your exact baseline is older, use only the missing prerequisite patches "
            "from the separate `26-28` bundle:\n\n" + "\n".join(rows) + "\n\n"
            "Verify their checksums and trees against `optional_prerequisites` in the "
            f"manifest. Then use this bundle for #{start} onward; do not apply #{start} twice. "
            "If a prerequisite is missing, stop and ask for the earlier package.\n\n"
        )
    if manifest["series"] == "29-32":
        fallback += (
            "The #28–#30 bundle overlaps this one. If you used it, use the exact "
            "post-#30 baseline in the table; do not apply #29 or #30 again.\n\n"
            "The sampler builders in #32 are 3080-only. Review their code or fixture "
            "tests, but do not build or install the .41 sampler on the 5090 as part "
            "of this code handoff.\n\n"
        )
    return f"""# Later 5090 sync: reviewed code only

Prepared locally on the 3080. Wait for the user to authorize transfer and
receiver work. This is not a show, working-state, or audio export.

Included PRs: {summary}. The SHA-256, size, permitted paths and expected
merged tree for each are in
[manifest.json](manifest.json). Verify them against the sender's receipt.
No media, TOEs, credentials, private story or sampler data, configuration
overrides or model files belong here.

Inspect the receiver checkout without edits. Use its full commit ID:

| Exact baseline | Missing patches, in order |
| --- | --- |
{table}

{fallback}A different commit may already include the changes. Compare the scoped
files and hunks first; report overlaps or unknown changes before applying.
Preserve all receiver-specific edits, including README and AGENTS. Do not
pull, reset, or force a patch over the working checkout.

Only in a separate clean review worktree, verify each selected patch with
`git apply --index --check --whitespace=error -- PATCH`. When authorized
to stage, repeat without `--check` and check that `git write-tree` equals
the expected tree for that patch on its exact baseline. Review the staged
diff, run the public-sync scan and focused fixture tests, and report before
committing, pushing, or changing the production checkout.

Keep `podcast.5090.26.toe`, its approved audio overlay, the .25 rollback,
the .27 MCP test copy and any newer versions intact. Do not run the 3080
verifier or rebinder on the 5090, open/save TOEs, change environments or
MCP settings, or start models. The receiver's own read-only check, when
requested, is `py -3.10 -B -m touchdesigner.verify_5090_audio_overlay`.
""".encode("utf-8")


def prepare(root, label, *, apply=False, series="26-28"):
    preflight.require(series in SERIES, "Choose a reviewed PR series.")
    prefix, selection = {
        "26-28": ((), REVIEWED_PATCHES),
        "28-30": (REVIEWED_PATCHES[:2], RECENT_PATCHES),
        "29-32": (REVIEWED_PATCHES, SAMPLER_PATCHES),
    }[series]
    base = prefix[-1].merged if prefix else BASE
    names = (*[p.filename for p in selection], NOTE_NAME, MANIFEST_NAME)
    root, relative, target = preflight.new_bundle_target(root, label, names)
    payloads = checked_patches(root, base=base, reviewed_patches=selection)
    verify_replay(root, payloads, base=base)
    patches = [record for record, _ in payloads]
    manifest = {
        "format": FORMAT, "series": series, "base": base, "target": patches[-1]["merged_commit"],
        "unique_paths": len({path for record in patches for path in record["paths"]}),
        "patches": patches, "preparation_status": "local_only_not_transferred",
        "verification": {
            "isolated_index_replay": "matched_each_merged_tree",
            "credential_pattern_scan": "passed", "patch_digests": "matched_pinned_bytes",
            "code_blobs_scanned": sum(len(record["paths"]) for record in patches),
        },
        "receiver_contacted": False, "native_changes": 0, "github_writes": 0,
    }
    if prefix:
        older = checked_patches(root, reviewed_patches=prefix)
        verify_replay(root, older + payloads)
        manifest["optional_prerequisites"] = {
            "series": "26-28", "patches": [record for record, _ in older],
        }
        manifest["verification"]["prerequisite_replay"] = "matched_each_merged_tree"
    guide = handoff_note(manifest)
    manifest["guide_sha256"] = hashlib.sha256(guide).hexdigest()
    receipt = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    if apply:
        files = [(record["file"], data) for record, data in payloads]
        files.extend(((NOTE_NAME, guide), (MANIFEST_NAME, receipt)))
        preflight.write_new_bundle(target, files)
    return {
        **manifest, "apply": apply, "bundle": relative, "network_calls": 0,
        "manifest_sha256": hashlib.sha256(receipt).hexdigest(),
        "local_files_written": len(names) if apply else 0,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Local sender checkout")
    parser.add_argument("--series", choices=SERIES, default="26-28",
                        help="Reviewed inclusive PR range (default: 26-28)")
    parser.add_argument("--label", required=True, help="Fresh label for a private code-only handoff")
    parser.add_argument("--apply", action="store_true", help="Write a fresh local bundle; never transfer")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.root, args.label, apply=args.apply, series=args.series), indent=2))
    except preflight.PreparationError as error:
        print(f"Code handoff not prepared: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Code handoff not prepared; invalid or inaccessible local data (contents suppressed).",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
