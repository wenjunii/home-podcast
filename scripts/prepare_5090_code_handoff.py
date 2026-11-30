"""Prepare the pinned PR #26–#28 code handoff locally for later 5090 staging.

No fetch, receiver contact, native project changes or transfer. The preview
replays the patches in a disposable Git index and writes no checkpoint.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from home_podcast import private_handoff as private
from scripts import prepare_5090_preflight_handoff as preflight

ROOT = Path(__file__).resolve().parents[1]
BASE = preflight.BASE
NOTE_NAME = preflight.NOTE_NAME
MANIFEST_NAME = "manifest.json"
FORMAT = "recovered-homes-5090-code-handoff-v1"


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


def checked_patches(root):
    """Read only explicit, content-pinned merged commits, never working files."""
    base = BASE
    payloads = []
    for reviewed in REVIEWED_PATCHES:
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
        preflight.require(not private.SECRET.search(data) and b"GIT binary patch" not in data,
                          "Unexpected credential pattern or binary patch; contents suppressed.")
        data.decode("utf-8", "strict")
        digest = hashlib.sha256(data).hexdigest()
        preflight.require(digest == reviewed.sha256, "A patch differs from the pinned reviewed bytes.")
        tree = preflight.local_git(root, "rev-parse", "--verify", result + "^{tree}")
        payloads.append(({
            "pull_request": reviewed.pr, "file": reviewed.filename, "base": base,
            "merged_commit": result, "expected_tree": tree.decode("ascii").strip(),
            "sha256": digest, "bytes": len(data), "paths": paths,
        }, data))
        base = result
    return payloads


def verify_replay(root, payloads):
    """Check the entire series without touching the live Git index or checkout."""
    with tempfile.TemporaryDirectory(prefix="recovered-homes-patch-replay-") as folder:
        index = Path(folder) / "handoff.index"
        preflight.local_git(root, "read-tree", BASE, index_path=index)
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
    return f"""# Later 5090 sync: reviewed code only

Prepared locally on the 3080. Wait for the user to authorize transfer and
receiver work. This is not a show, working-state, or audio export.

The patches are PR #26 (3080-only .41 preflight), #27 (sender helper for
that preflight), and #28 (edition-aware working-state handoff). The SHA-256,
size, permitted paths and expected merged tree for each are in
[manifest.json](manifest.json). Verify them against the sender's receipt.
No media, TOEs, credentials, configuration overrides or model files belong here.

Inspect the receiver checkout without edits. Use its full commit ID:

| Exact baseline | Missing patches, in order |
| --- | --- |
{table}

A different commit may already include the changes. Compare the scoped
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


def prepare(root, label, *, apply=False):
    names = (*[p.filename for p in REVIEWED_PATCHES], NOTE_NAME, MANIFEST_NAME)
    root, relative, target = preflight.new_bundle_target(root, label, names)
    payloads = checked_patches(root)
    verify_replay(root, payloads)
    patches = [record for record, _ in payloads]
    manifest = {
        "format": FORMAT, "base": BASE, "target": patches[-1]["merged_commit"],
        "unique_paths": len({path for record in patches for path in record["paths"]}),
        "patches": patches, "preparation_status": "local_only_not_transferred",
        "verification": {
            "isolated_index_replay": "matched_each_merged_tree",
            "credential_pattern_scan": "passed", "patch_digests": "matched_pinned_bytes",
        },
        "receiver_contacted": False, "native_changes": 0, "github_writes": 0,
    }
    receipt = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    if apply:
        files = [(record["file"], data) for record, data in payloads]
        files.extend(((NOTE_NAME, handoff_note(manifest)), (MANIFEST_NAME, receipt)))
        preflight.write_new_bundle(target, files)
    return {
        **manifest, "apply": apply, "bundle": relative, "network_calls": 0,
        "manifest_sha256": hashlib.sha256(receipt).hexdigest(),
        "local_files_written": len(names) if apply else 0,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Local sender checkout")
    parser.add_argument("--label", required=True, help="Fresh label for a private code-only handoff")
    parser.add_argument("--apply", action="store_true", help="Write the five local files; never transfer")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.root, args.label, apply=args.apply), indent=2))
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
