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
DEFERRED_FORMAT = "recovered-homes-5090-deferred-code-handoff-v1"
SERIES = ("26-28", "28-30", "29-32", "30-34", "31-36", "32-38", "32-39", "34-41", "34-41-merged")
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


DEFERRED_PREREQUISITES = REVIEWED_PATCHES + (
    replace(RECENT_PATCHES[1], filename="01-pr29-repeatable-5090-code-handoff.patch"),
)
DEFERRED_PATCHES = (
    replace(SAMPLER_PATCHES[1], filename="01-pr30-41-story-index-sampler.patch"),
    replace(SAMPLER_PATCHES[2], filename="02-pr31-repeatable-pr28-through-30.patch"),
    replace(SAMPLER_PATCHES[3], filename="03-pr32-private-41-sampler-build.patch"),
    ReviewedPatch(
        33, "e1d859547fc1b831e1ce09075acfe4158242d3d7",
        "04-pr33-repeatable-pr29-through-32.patch",
        "72bf81a210467d548fa5869e8b4a18033ff8c6385671ec16c86dfe028f91e4e2",
        (("M", "README.md"), ("M", "scripts/prepare_5090_code_handoff.py"),
         ("M", "tests/test_prepare_5090_code_handoff.py")),
    ),
)
# This is the exact tested draft head, not a merge into main. It is never
# emitted as part of the merged patch list or as an ordinary .patch file.
PR34_CANDIDATE = ReviewedPatch(
    34, "2b5eafb620be2859c0b471b490af3f42d754e309",
    "05-pr34-3080-transition-rehearsal.patch.hold",
    "6b5a6ebf2d5bd819f7ac2237b7eac5e8e072c959bab6d776702ef118116f7dff",
    (("M", "README.md"), ("M", "scripts/prepare_41_sampler_native.py"),
     ("A", "scripts/prepare_41_sampler_rehearsal.py"), ("M", "scripts/sampler_41_archive.py"),
     ("M", "scripts/sampler_41_assets.py"), ("M", "tests/test_prepare_41_sampler.py"),
     ("A", "tests/test_prepare_41_sampler_rehearsal.py"), ("A", "touchdesigner/sampler_41_rehearsal.py"),
     ("M", "touchdesigner/sampler_41_sequencer.py")),
)

# The prior 30-34 export remains immutable. The 31-36 export pins the
# *merged* #34 commit separately; its diff bytes match the tested draft.
LIBRARY_PREREQUISITES = DEFERRED_PREREQUISITES + (SAMPLER_PATCHES[1],)
LIBRARY_PATCHES = (
    replace(DEFERRED_PATCHES[1], filename="01-pr31-repeatable-pr28-through-30.patch"),
    replace(DEFERRED_PATCHES[2], filename="02-pr32-private-41-sampler-build.patch"),
    replace(DEFERRED_PATCHES[3], filename="03-pr33-repeatable-pr29-through-32.patch"),
    replace(PR34_CANDIDATE, merged="441dd463f5bcb728242bb598b0ddd5c3e3d35f0c",
            filename="04-pr34-3080-transition-rehearsal.patch"),
    ReviewedPatch(
        35, "aa3457beac5b924dc7ca59b67019ba13eeec82f8",
        "05-pr35-repeatable-pr30-through-34.patch",
        "7765b0443627b7d8a0ef718cd9e47d28865a14c2a40311c2c305068b5bba33f5",
        DEFERRED_PATCHES[-1].changes,
    ),
    ReviewedPatch(
        36, "775cfc48c4c4669ecaa075712ae064dc8a4f14e3",
        "06-pr36-private-41-story-library.patch",
        "4810bd8d380112be653df34a7bb7ed77fe174fd7eaf2e4ef3355355852731f24",
        (("M", "README.md"), ("A", "scripts/build_41_story_library.py"),
         ("A", "scripts/story_library_41_client.py"), ("A", "scripts/story_library_41_page.py"),
         ("A", "tests/test_build_41_story_library.py")),
    ),
)


ASTRA_PREREQUISITES = REVIEWED_PATCHES + SAMPLER_PATCHES[:3]
ASTRA_PATCHES = tuple(
    replace(item, filename=f"{index:02d}" + item.filename[2:])
    for index, item in enumerate(LIBRARY_PATCHES[1:], 1)
) + (
    ReviewedPatch(
        37, "aca7a542205518d799886dae656fafef8dfd15ff",
        "06-pr37-repeatable-pr31-through-36.patch",
        "6cefbb0a14ae2a582941ad48b4ea7df41b7614dd69c333e6fd51c2fb49005d29",
        DEFERRED_PATCHES[-1].changes,
    ),
)
PR38_CANDIDATE = ReviewedPatch(
    38, "ef0c3ab8f033010f7fef593eea6b62a3691d0014",
    "07-pr38-astra-extra-high.patch.hold",
    "2216cdde995908412153517b25e9125676c6db78fd29ad627e7bdbb413ca157a",
    (("A", ".codex/config.toml"), ("M", ".gitignore"), ("M", "AGENTS.md"),
     ("M", "README.md"), ("M", "scripts/check_public_sync.py"), ("M", "tests/test_public_sync.py")),
)
# The squash merge has the same reviewed bytes, but a different commit ID.
# Rebuilding 32-39 needs only the merged history, not the old draft object.
PR38_MERGED = replace(
    PR38_CANDIDATE, merged="8dde54e71cf3b3b8d6a661714626b24f9592d261",
    filename="07-pr38-astra-extra-high.patch",
)
ASTRA_MERGED_PATCHES = ASTRA_PATCHES + (
    PR38_MERGED,
    ReviewedPatch(
        39, "76f340c19170fa32d7c3f866055d3504370d1b38",
        "08-pr39-repeatable-pr32-through-38.patch",
        "acf09fbf939e6063d69ec160e2e906f298f9b191af596ebd5d365ae9b5d4b807",
        ASTRA_PATCHES[-1].changes,
    ),
)
# Preserve the original reviewed records (including the exact #38 merge).
# Only the exported filenames are renumbered for the new series.
EXHIBITION_PREREQUISITES = REVIEWED_PATCHES + SAMPLER_PATCHES + (LIBRARY_PATCHES[2],)
EXHIBITION_PATCHES = ASTRA_MERGED_PATCHES[2:] + (
    ReviewedPatch(
        40, "2a8a0a7ff74eee0e54b65ae75cd6ee4298996d0c",
        "07-pr40-repeatable-pr32-through-39.patch",
        "55c4d3b17119c45d014029163a7344020d271b7e6baae6a50286ccbb2197177c",
        ASTRA_PATCHES[-1].changes,
    ),
)
PR41_CANDIDATE = ReviewedPatch(
    41, "19c2ea9cbc77b98e112496adee0c2af6a580a9eb",
    "08-pr41-curated-3080-exhibition.patch.hold",
    "5c8274b4590e248c8fe26b8d63998da5b59a33006de938b5779ad28bab735a54",
    (("M", "README.md"), ("A", "scripts/backup_41_exhibition.py"),
     ("A", "scripts/backup_41_sampler.py"), ("M", "scripts/build_41_story_index.py"),
     ("M", "scripts/build_41_story_library.py"), ("A", "scripts/prepare_41_exhibition.py"),
     ("M", "scripts/prepare_41_sampler_review.py"), ("A", "scripts/report_41_exhibition.py"),
     ("M", "scripts/story_library_41_client.py"), ("A", "scripts/story_library_41_curator.py"),
     ("M", "scripts/story_library_41_page.py"), ("A", "tests/test_41_exhibition.py"),
     ("A", "tests/test_41_exhibition_monitor.py"), ("M", "tests/test_build_41_story_index.py"),
     ("M", "tests/test_build_41_story_library.py"), ("A", "touchdesigner/exhibition_41.py"),
     ("A", "touchdesigner/exhibition_41_callbacks.py"), ("A", "touchdesigner/exhibition_41_controller.py"),
     ("A", "touchdesigner/exhibition_monitor.py")),
)

# The squash merge has the same patch bytes, but the candidate commit is
# neither a dependency nor an acceptable substitute for the merged commit.
PR41_MERGED = replace(
    PR41_CANDIDATE, merged="127c7ff900f6c03fab66fc7a92511d09e7c56b07",
    filename="08-pr41-curated-3080-exhibition.patch",
)
EXHIBITION_MERGED_PATCHES = EXHIBITION_PATCHES + (PR41_MERGED,)
PR42_COMMIT = "610270366ac070ea5f725ac572657caf9adf3442"  # Receiver guide only.

# Only the two reviewed #38 commits may supply these exact Git blobs.
# Never open a local .codex file or relax the general path policies.
PR38_BLOBS = {
    ".codex/config.toml": "2f8fb5467cb789a74030f66a622809c4a8b00d65ad56ed0dc5534acdfe24bc48",
    ".gitignore": "52c04d47f3225227fa96e8ac85fb9f29847cc2075ff6c4671556b351bd0cdcdb",
}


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
        pinned = PR38_BLOBS.get(name) if commit in (PR38_CANDIDATE.merged, PR38_MERGED.merged) else None
        source = Path(name).suffix in {".py", ".md"} and check_public_sync.allowed_path(name)
        preflight.require(name in paths and name not in seen and (source or pinned is not None)
                          and mode in {b"100644", b"100755"} and kind == b"blob"
                          and size.isdigit() and int(size) <= 5 * 1024 * 1024,
                          "Unexpected non-source or oversized file in a reviewed commit.")
        data = preflight.local_git(root, "cat-file", "blob", oid.decode("ascii"))
        if pinned is not None:
            preflight.require(mode == b"100644" and hashlib.sha256(data).hexdigest() == pinned,
                              "Unreviewed PR #38 settings; contents suppressed.")
        preflight.require(len(data) == int(size) and b"\0" not in data
                          and not check_public_sync.SECRET.search(data),
                          "Invalid source blob or credential-shaped content; contents suppressed.")
        data.decode("utf-8", "strict")
        seen.add(name)
    preflight.require(seen == set(paths), "The source blob audit did not cover all reviewed paths.")


def checked_patches(root, *, base=None, reviewed_patches=None):
    """Read only explicit, content-pinned commits, never working files.

    A caller verifying a held draft must keep that record out of the merged series.
    """
    base = BASE if base is None else base
    reviewed_patches = REVIEWED_PATCHES if reviewed_patches is None else reviewed_patches
    payloads = []
    for reviewed in reviewed_patches:
        result = reviewed.merged
        parents = preflight.local_git(root, "rev-list", "--parents", "-n", "1", result)
        preflight.require(parents.decode("ascii").split() == [result, base],
                          "The pinned commits do not match the reviewed sequence.")
        expected = b"".join(
            f"{status}\0{name}\0".encode("ascii") for status, name in reviewed.changes
        )
        names = preflight.local_git(root, "diff", "--name-status", "--no-renames", "-z", base, result, "--")
        preflight.require(names == expected, "A reviewed commit has unexpected changed paths.")
        is_pr38 = reviewed in (PR38_CANDIDATE, PR38_MERGED)
        paths = [name if is_pr38 and name in PR38_BLOBS else private.safe_name(name)
                 for _, name in reviewed.changes]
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
                              "Patch replay did not reproduce the pinned tree.")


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


def deferred_note(manifest):
    rows = manifest["patches"]
    candidate = manifest["held_candidate"]
    baseline_rows = []
    for i, rec in enumerate(rows):
        baseline_rows.append(f"| After #{rec['pull_request']-1}: `{rec['base']}` | "
                             + ", ".join(f"`{other['file']}`" for other in rows[i:]) + " |")
    baseline_rows.append(f"| After #33: `{manifest['target']}` | None. #34 stays held. |")
    table = "\n".join(baseline_rows)
    return f"""# Deferred 5090 code handoff: PRs #30-#34

Prepared on the 3080 only. **Do not transfer, apply or start anything on
the 5090 until the user authorizes the later sync.** This package is source
code, documentation and fixture tests only, not a show or an audio update.

- #30 builds the private .41 story index and sampler cue data.
- #31, #33 make earlier sender-side code handoffs repeatable.
- #32 adds the private listening and 3080 native sampler builders.
- **#34 is held.** Its transition rehearsal and data-driven sampler changes
  are in `{candidate['file']}`, not in the merged patch sequence.

No audio, captions, TOEs, private story or sampler data, workbook,
credentials, settings or model files are included. The 3080-only tools
are here for code review, not to be run on the 5090.

## Once the user authorizes sync

1. Check the 5090 checkout's full commit ID and local edits without making
   changes. Verify `manifest.json` against the sender's checksum. Verify
   each selected file's SHA-256, size, allowed paths and expected tree.
   Use only the missing suffix of the merged series:

| Exact receiver baseline | Merged patches still missing, in order |
| --- | --- |
{table}

If the earlier #29-#32 handoff already reached the exact post-#32 baseline,
only the #33 patch is missing from the merged sequence. For a baseline before
#29, use the missing prerequisites from the separate #26-#28 and #29-#32
bundles. Their individual hashes and expected trees are listed under
`optional_prerequisites` in the manifest, but their patch files are not
copied here. Never reapply a patch already present. If the commit is
different (including a local replay) compare its tree and scoped changes;
stop if the baseline or local overlaps cannot be verified.

2. Work only in a separate clean 5090 review worktree. At the correct
   baseline run `git apply --index --check --whitespace=error -- PATCH`
   for each selected merged patch, then, when authorized, stage it with
   `git apply --index --whitespace=error -- PATCH`. Compare
   `git write-tree` to the corresponding `expected_tree` after each step.
   Stop on a mismatch or conflict. Never pull, reset or force patches
   onto the production checkout.

3. **Do not stage the held file.** The `.hold` suffix is intentional. Before
   #34 can be included, recheck that the PR actually merged, review its
   GitHub checks, verify that its merge has the expected #33 parent and the
   exact candidate tree in the manifest, and obtain the user's sync go-ahead.
   A squash merge can have a different commit ID with the same tree. If the
   parent, changes or tree differ, ask the 3080 sender for a refreshed patch.

4. Review the staged diff, run `git diff --cached --check`,
   `py -3.10 -B -m scripts.check_public_sync`, and the focused fixture tests
   for the handoff, story index and sampler. Report the result before
   committing, pushing, or modifying the live checkout.

Preserve the receiver's README and AGENTS edits, all 5090 project versions,
the approved audio overlay, renderer and MCP settings, models and
environments. Do not run the 3080 .41 verifier, rebinder, sampler build,
or rehearsal on the 5090. No TouchDesigner or model server startup is
needed to review the code. The existing 5090 overlay verifier
(`py -3.10 -B -m touchdesigner.verify_5090_audio_overlay`) stays read-only
and should be used only when separately requested.
""".encode("utf-8")


def library_note(rows):
    table = "\n".join(
        f"| #{row['pull_request'] - 1} | `{row['base']}` | #{row['pull_request']} through #36 |"
        for row in rows[:-1]
    )
    return f"""# 5090 code handoff: merged PRs #31-#36

Prepared on the 3080 only. Wait for explicit user authorization before any
transfer, staging or receiver work. This is not a show or media export.

- #31, #33 and #35 reproduce older sender-side handoffs.
- #32 adds the private listening rehearsal and separate 3080 sampler builders.
- #34 adds isolated transition rehearsal. This is the actual merge, not the
  old held draft. Leave the earlier .patch.hold file alone.
- #36 adds offline .41 library code, read-only verification and tests.
  No library HTML, private index, recordings, story data, credentials,
  TOEs, model files or local settings are shipped.

## Later, after authorization

1. Verify manifest.json with the SHA-256 supplied separately by the sender.
   Check guide_sha256, each patch filename, SHA-256, byte size and paths.
   Inspect git status, HEAD and its tree without modifying production.

| Already at | Exact commit | Missing PRs in order |
| --- | --- | --- |
{table}
| #35 | `{rows[-1]['base']}` | #36 only |
| #36 | `{rows[-1]['merged_commit']}` | None |

Use only the missing suffix. Do not stack overlapping bundles. Before #30,
consult optional_prerequisites for the missing #26-#30 patches in the
separate #26-#28 and #29-#32 bundles. If the baseline is different, compare
trees and local edits first. Stop on missing prerequisites, unknown local
changes, conflicts or any mismatch.

2. Only in a separate clean review worktree at the verified baseline,
   check each selected patch in order with
   `git apply --index --check --whitespace=error -- PATCH`.
   When authorized to stage, repeat without --check and compare
   `git write-tree` to its expected_tree before continuing.
3. Review the staged diff, run `git diff --cached --check` and
   `py -3.10 -B -m scripts.check_public_sync`. Run fixture tests for the
   handoff, story index, sampler and library. Report before committing,
   pushing or changing production. Never pull, reset or force changes.

Preserve receiver README and AGENTS edits, .26 and its audio overlay, .25
rollback, .27 MCP test and any newer projects, renderers, MCP, models and
environments. Do not run 3080 builders, verifiers or rebinders on the 5090.
No TouchDesigner or model server startup is needed.
""".encode("utf-8")


def astra_note(manifest):
    rows = manifest["patches"]
    held = manifest["held_candidate"]
    table = "\n".join(
        f"| #{row['pull_request'] - 1} | `{row['base']}` | #{row['pull_request']} through #37 |"
        for row in rows[:-1]
    )
    return f"""# Later 5090 handoff: PRs #32-#38

Prepared privately on the 3080. **No transfer or receiver changes are
authorized.** Wait for a separate request. The six ordinary patches are
the merged series through #37. #38 is not part of that series.

- #32 and #34: private .41 sampler and isolated 3080 transition rehearsal.
- #33, #35 and #37: repeatable sender-side handoff tools.
- #36: offline .41 story library builder and read-only verification.
- **#38 is an open draft at preparation.** `{held['file']}` contains the
  reviewed GPT-6.3 Astra / Extra High project defaults, documentation,
  ignore rules, sync checks and tests. Do not rename, stage or apply it.

No private story data, generated library, audio, native projects, model
weights, personal Codex settings, server configuration or keys are included.

## When a later transfer is authorized

1. Verify `manifest.json` against the SHA-256 supplied separately by the
   sender. Check `guide_sha256`, each file, byte count, hash and change list.
   Inspect receiver status, HEAD, tree and local edits without changing them.
   Use only the missing merged patches, in order:

| Receiver | Exact commit | Needed from this package |
| --- | --- | --- |
{table}
| #36 | `{rows[-1]['base']}` | #37 only |
| #37 | `{manifest['target']}` | None |

If before #31, consult `optional_prerequisites` for the missing #26-#31
files in the separate #26-#28 and #29-#32 packages. Do not stack overlapping
packages. For other commits, including local replays or later merges, compare
trees and individual changes first. Stop on missing files, mismatches,
unexplained differences or conflicts.

2. Only in a separate clean review worktree, check each selected patch with
   `git apply --index --check --whitespace=error -- PATCH`. When authorized
   to stage it, repeat without `--check`. Verify `git write-tree` against
   `expected_tree` after each patch. Never pull, reset or force changes into
   the production checkout.

3. **Keep #38 held.** After a verified merge, confirm successful checks,
   the exact #37 parent and the candidate tree `{held['expected_tree']}`. A squash
   commit may have a different commit ID. Request a refreshed merged patch
   from the sender; do not use this draft as a substitute. Preserve any
   existing receiver `.codex/config.toml`, README and AGENTS edits. Report
   overlaps without exposing local settings or credentials.

4. Run `git diff --cached --check`, `py -3.10 -B -m scripts.check_public_sync`
   and the relevant handoff, sampler, story library and public-sync fixture
   tests. Report results before committing, pushing or changing production.

Preserve all receiver projects, including .26 and its audio overlay,
.25 rollback, .27 MCP test and newer versions, plus renderer and MCP
settings, models and environments. Do not run any 3080 builder, verifier,
rebinder or rehearsal on the 5090. Do not open TouchDesigner or start servers.
""".encode("utf-8")


def merged_astra_note(rows):
    table = "\n".join(
        f"| #{row['pull_request'] - 1} | `{row['base']}` | #{row['pull_request']} through #39 |"
        for row in rows[:-1]
    )
    return f"""# Deferred 5090 handoff: merged PRs #32-#39

Prepared locally on the 3080. **Wait for separate user authorization before
any transfer, receiver inspection or staging.** This is a code handoff, not
a show or media export. Nothing starts or installs automatically.

- #32 and #34: 3080 sampler builders and isolated transition rehearsal.
- #33, #35, #37 and #39: sender tools for reproducing earlier handoffs.
- #36: offline .41 library code, verification and tests.
- #38: GPT-6.3 Astra / Extra High project defaults and public-sync guards.
  The only Codex settings included are the two reviewed project defaults.
  Keep existing receiver overrides and never copy personal settings or keys.

This snapshot uses all eight actual merges. Use its ordinary #38 patch, not
the previous draft. Leave older packages intact. The historical command
`--series 32-38` still reproduces the older held snapshot, not this package.

## Only after authorization

1. Compare the SHA-256 of `manifest.json` with the sender checksum supplied
   separately. Verify `guide_sha256`, each patch name, hash, byte count,
   base, change list and expected tree. Check the receiver commit, tree and
   local edits before making changes. Use only the missing updates:

| Already at | Exact commit | Missing PRs in order |
| --- | --- | --- |
{table}
| #38 | `{rows[-1]['base']}` | #39 only |
| #39 | `{rows[-1]['merged_commit']}` | None |

For a baseline before #31, use `optional_prerequisites` to identify missing
patches from the separate #26-#28 and #29-#32 packages. Do not stack
overlapping packages. For other commits, including earlier patch replays
or later merges, compare trees and scoped differences first. Stop on
missing prerequisites, conflicts, unknown edits or any mismatch.

2. Use only a separate clean review worktree at the verified baseline.
   Check each selected patch with
   `git apply --index --check --whitespace=error -- PATCH`. When authorized
   to stage, repeat without `--check`. Compare `git write-tree` after each
   patch to its `expected_tree`. Do not pull, reset or force changes.
3. Run `git diff --cached --check` and
   `py -3.10 -B -m scripts.check_public_sync` plus the focused fixture tests
   for the handoff, public sync, story index, sampler and library. Report
   results before committing, pushing or touching the live checkout.

Preserve local README, AGENTS and `.codex/config.toml` edits, the 5090 .26
show and approved audio overlay, .25 rollback, .27 MCP test and any newer
projects. Do not run 3080 builders, verifiers or rebinders on the 5090.
Do not open TouchDesigner, change renderer or MCP settings, start servers
or models, or modify environments. No audio, TOEs, library HTML, private
story data, model weights or credentials are included.
""".encode("utf-8")


def exhibition_note(manifest):
    merged, hold = manifest["patches"], manifest["held_candidate"]
    table = "\n".join(
        f"| #{row['pull_request'] - 1} | {row['base']} | #{row['pull_request']} through #40 |"
        for row in merged[:-1]
    )
    return f"""# Deferred 5090 code handoff | PRs #34 through #41

Prepared locally on the 3080. No transfer or changes on the 5090 are
authorized. Wait for separate authorization. This is code, not a playback
package or an upgrade of the receiver's TouchDesigner projects.

- #34: isolated 3080 rehearsal and sampler transition checks.
- #35, #37, #39 and #40: sender-side tools to reproduce earlier handoffs.
- #36: private .41 library builder and verifier, not the library itself.
- #38: GPT-6.3 Astra / Extra High project defaults, ignore and public-sync
  checks. Only the two reviewed project defaults are included. Preserve
  receiver-specific overrides and never expose credentials.
- #41: offline curation, separate 3080 exhibition, backup checks and session
  reporting. OPEN when prepared. Not part of the seven merged patches.

## Hold #41

{hold['file']} is a reference only. Never rename, apply or stage a .hold file.
After merge, check GitHub checks and verify the actual merge has parent
{manifest['target']} and tree {hold['expected_tree']}.
The reviewed branch head is {hold['candidate_commit']}; squash merge IDs can differ.
Request a fresh, verified merged patch before including #41. If the merge
differs, stop and request a new review. If all eight are required, wait for
that refreshed package. Never stack overlapping packages.

## Only after the user authorizes the later sync

1. Compare manifest.json to the sender's separately recorded SHA-256.
   Verify guide_sha256 and all file names, sizes, patch digests, paths and
   expected Git trees, including the held file. Stop on any discrepancies.
   Inspect the receiver commit, tree, branch and edits without changing them.
   For exact baselines use only the missing merged patches:

| Already at | Exact commit | Missing merged updates from this package |
| --- | --- | --- |
{table}
| #39 | {merged[-1]['base']} | #40 only |
| #40 | {manifest['target']} | None |

2. Earlier than #33? See optional_prerequisites in the manifest for missing
   #26-#33 patches from separate packages. Apply nothing if missing. For
   another commit, a local replay, or a newer merge compare the trees and
   exact changes first. Never duplicate changes. Preserve local README,
   AGENTS, .gitignore and .codex/config.toml edits. Report conflicts without
   printing private settings or secrets.
3. Only in a separate clean review worktree at the verified baseline,
   check each selected patch in order with
   git apply --index --check --whitespace=error -- PATCH
   and if authorized to stage, repeat without --check. Compare git write-tree
   with expected_tree after each patch. Stop on conflicts, scope drift or
   hash mismatches. Do not pull, reset, force, commit or push.
4. Run git diff --cached --check and py -3.10 -B -m scripts.check_public_sync
   plus the applicable handoff, sampler, library and public-sync fixture tests.
   Report the exact scope and results before any live checkout change.

Keep the 5090 .26 show and its approved audio overlay, .25 rollback, .27 MCP
test and all newer projects intact. Do not open TouchDesigner, run 3080
builders/verifiers/rebinders on the receiver, start servers/models, or alter
MCP, renderer, local settings or environments. No audio, private story data,
library HTML, native projects, session logs, weights or credentials included.
""".encode("utf-8")


def merged_exhibition_note(patches):
    table = "\n".join(
        f"| #{row['pull_request'] - 1} | {row['base']} | #{row['pull_request']} through #41 |"
        for row in patches[:-1]
    )
    return f"""# Deferred 5090 code handoff | Merged PRs #34 through #41

Prepared on the 3080. No transfer or receiver access is authorized by this
package. Wait for separate user authorization before copying or staging.
This is code only, not an update to the 5090 show, audio or native project.

Eight actual merges are included. Use this folder instead of the earlier
#34-#41 candidate. Never rename or apply a .hold file. The last patch comes
from the actual #41 merge. PR #42 reproduces the earlier held snapshot and
is not part of this eight-update set.

- #34: isolated 3080 sampler transition rehearsal.
- #35, #37, #39 and #40: sender-side handoff tools.
- #36: offline .41 library builder and verification, not the library itself.
- #38: GPT-6.3 Astra / Extra High project defaults and public-sync checks.
  Preserve local overrides; only two reviewed project defaults are supplied.
- #41: offline curation, separate 3080 exhibition player, private backup
  verification and stability reporting code. No show assets are included.

## After authorization only

1. Compare the SHA-256 of manifest.json to the separate sender checksum.
   Verify guide_sha256, all eight filenames, digests, sizes, exact changed
   paths and the base/target chain. Stop if anything is unexpected.
2. Inspect the receiver's HEAD, tree, working state and local edits first.
   Use ONLY missing changes, in order. Do not pull or stack packages.

| Already at | Exact commit | Missing updates in this package |
| --- | --- | --- |
{table}
| #40 | {patches[-1]['base']} | #41 only |
| #41 | {patches[-1]['merged_commit']} | None |
| #42 | {PR42_COMMIT} | None |

For a baseline before #33, see optional_prerequisites for the required
earlier patches from the 26-28, 29-32 and 31-36 bundles. Those files are
not included. For other baselines, local replays or newer versions, compare
the tree and individual changes first. Stop on missing dependencies,
unexplained differences or conflicts. Never overwrite local README, AGENTS,
.gitignore or .codex/config.toml edits. Do not print private settings.

3. Work only in a separate clean review worktree at the verified baseline.
   For each selected patch run git apply --index --check --whitespace=error -- PATCH.
   If authorized to stage, repeat without --check, then compare git write-tree
   to that patch's expected_tree. Do not reset, force, commit or push.
4. Run git diff --cached --check and py -3.10 -B -m scripts.check_public_sync.
   Run the applicable handoff, public-sync, sampler, library and exhibition
   fixture tests. Report results before any live checkout change.

Keep all 5090 projects including .26 and its audio overlay, .25 rollback,
.27 MCP test and newer versions intact. Do not start TouchDesigner, servers
or models, change MCP or renderer settings, or run 3080 builders, verifiers
or rebinders on the receiver. No personal settings, credentials, private
story data, audio, native projects, model weights or session logs included.
""".encode("utf-8")


def finish_bundle(relative, target, payloads, manifest, guide, *, apply):
    manifest["guide_sha256"] = hashlib.sha256(guide).hexdigest()
    receipt = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    files = [(record["file"], data) for record, data in payloads]
    files.extend(((NOTE_NAME, guide), (MANIFEST_NAME, receipt)))
    if apply:
        preflight.write_new_bundle(target, files)
    return {
        **manifest, "apply": apply, "bundle": relative, "network_calls": 0,
        "manifest_sha256": hashlib.sha256(receipt).hexdigest(),
        "local_files_written": len(files) if apply else 0,
    }


def prerequisite_bundle(pr):
    if pr <= 28:
        return "5090-pr26-through-28-v1"
    if pr <= 32:
        return "5090-pr29-through-32-v1"
    preflight.require(pr == 33, "Missing prerequisite package mapping.")
    return "5090-pr31-through-36-v1"


def checked_selection(root, label, prefix, selection, *, renumber=False):
    """Validate original pinned records before assigning package-local filenames."""
    filenames = [record.filename for record in selection]
    if renumber:
        filenames = [f"{i:02d}" + name[2:] for i, name in enumerate(filenames, 1)]
    names = (*filenames, NOTE_NAME, MANIFEST_NAME)
    preflight.require(len(set(names)) == len(names), "Duplicate handoff filename.")
    root, relative, target = preflight.new_bundle_target(root, label, names)
    base = prefix[-1].merged if prefix else BASE
    payloads = checked_patches(root, base=base, reviewed_patches=selection)
    for (record, _), filename in zip(payloads, filenames):
        record["file"] = filename
    verify_replay(root, payloads, base=base)
    earlier = checked_patches(root, reviewed_patches=prefix) if prefix else []
    if earlier:
        verify_replay(root, earlier + payloads)
    return relative, target, base, payloads, [record for record, _ in earlier]


def prepare_deferred(root, label, *, series, apply):
    if series == "34-41":
        prefix, patches, candidate = EXHIBITION_PREREQUISITES, EXHIBITION_PATCHES, PR41_CANDIDATE
        preflight.require(len(patches) == 7 and patches[4] == PR38_MERGED,
                          "The 34-41 series requires seven merged patches, including the #38 merge.")
        note = exhibition_note
    elif series == "32-38":
        prefix, patches, candidate = ASTRA_PREREQUISITES, ASTRA_PATCHES, PR38_CANDIDATE
        note = astra_note
    elif series == "30-34":
        prefix, patches, candidate = DEFERRED_PREREQUISITES, DEFERRED_PATCHES, PR34_CANDIDATE
        note = deferred_note
    else:
        raise preflight.PreparationError("Unknown deferred series.")
    start, end = map(int, series.split("-"))
    preflight.require(tuple(item.pr for item in prefix) == tuple(range(26, start))
                      and tuple(item.pr for item in patches) == tuple(range(start, end))
                      and all(item.filename.endswith(".patch") for item in patches),
                      "The merged patch sequence does not match the reviewed range.")
    preflight.require(candidate.pr == end and candidate.filename.endswith(".patch.hold"),
                      "The candidate patch must use a held filename.")
    selection = (*patches, candidate)
    relative, target, base, all_payloads, older = checked_selection(
        root, label, prefix, selection, renumber=series == "34-41")
    merged = all_payloads[:-1]
    for record in older:
        record["separate_bundle"] = prerequisite_bundle(record["pull_request"])
    held = dict(all_payloads[-1][0])
    held["candidate_commit"] = held.pop("merged_commit")
    held["source_pr_url"] = f"https://github.com/wenjunii/home-podcast/pull/{end}"
    held["status"] = "hold_open_unmerged" if series == "34-41" else "hold_open_draft"
    held["may_apply"] = False
    verification = {
        "patches": "pinned_text_only_bytes_and_changed_paths_verified",
        "code_blobs": "changed_source_files_scanned_for_credentials",
    }
    if series in {"32-38", "34-41"}:
        verification["code_blobs"] = "all_changed_blobs_scanned_with_reviewed_codex_defaults_only"
        verification["code_blobs_scanned"] = sum(len(row["paths"]) for row, _ in all_payloads)
    if series == "34-41":
        verification["pr38_settings"] = "matched_reviewed_project_defaults_only"
    verification.update(
        isolated_git_index_replay="all_merged_trees_and_held_candidate_tree_match",
        earlier_baseline_replay=f"verified_26_through_{start - 1}_with_successors",
    )
    manifest = {
        "format": DEFERRED_FORMAT,
        "series": series,
        "preparation_status": "local_only_not_transferred",
        "base": base,
        "merged_through": end - 1,
        "target": patches[-1].merged,
        "patches": [record for record, _ in merged],
        "held_candidate": held,
        "optional_prerequisites": {
            "range": f"26-{start - 1}", "not_included": True, "patches": older,
        },
        "transfer_requires_fresh_user_authorization": True,
        "candidate_release_requires_matching_merged_parent_and_tree": True,
        "receiver_contacted": False,
        "receiver_changes": 0,
        "native_changes": 0,
        "github_writes": 0,
        "verification": verification,
        "unique_paths": len({path for record, _ in all_payloads for path in record["paths"]}),
    }
    return finish_bundle(relative, target, all_payloads, manifest, note(manifest), apply=apply)


def prepare(root, label, *, apply=False, series="26-28"):
    preflight.require(series in SERIES, "Choose a reviewed PR series.")
    if series in {"30-34", "32-38", "34-41"}:
        return prepare_deferred(root, label, series=series, apply=apply)
    prefix, selection = {
        "26-28": ((), REVIEWED_PATCHES),
        "28-30": (REVIEWED_PATCHES[:2], RECENT_PATCHES),
        "29-32": (REVIEWED_PATCHES, SAMPLER_PATCHES),
        "31-36": (LIBRARY_PREREQUISITES, LIBRARY_PATCHES),
        "32-39": (ASTRA_PREREQUISITES, ASTRA_MERGED_PATCHES),
        "34-41-merged": (EXHIBITION_PREREQUISITES, EXHIBITION_MERGED_PATCHES),
    }[series]
    if series == "31-36":
        preflight.require(tuple(p.pr for p in prefix + selection) == tuple(range(26, 37))
                          and len(selection) == 6 and all(p.filename.endswith(".patch") for p in selection),
                          "The library series needs five prerequisites and six merged patches.")
    if series == "32-39":
        preflight.require(tuple(p.pr for p in prefix) == tuple(range(26, 32))
                          and tuple(p.pr for p in selection) == tuple(range(32, 40))
                          and selection[-2] == PR38_MERGED
                          and all(p.filename.endswith(".patch") for p in selection),
                          "The 32-39 series requires eight merged patches, including the #38 merge.")
    if series == "34-41-merged":
        preflight.require(tuple(p.pr for p in prefix) == tuple(range(26, 34))
                          and tuple(p.pr for p in selection) == tuple(range(34, 42))
                          and selection[4] == PR38_MERGED and selection[-1] == PR41_MERGED
                          and all(p.filename.endswith(".patch") for p in selection),
                          "The 34-41-merged series requires the actual #38 and #41 merges.")
    relative, target, base, payloads, older = checked_selection(
        root, label, prefix, selection, renumber=series == "34-41-merged")
    patches = [record for record, _ in payloads]
    manifest = {
        "format": FORMAT, "series": series.removesuffix("-merged"), "base": base,
        "target": patches[-1]["merged_commit"],
        "unique_paths": len({path for record in patches for path in record["paths"]}),
        "patches": patches, "preparation_status": "local_only_not_transferred",
    }
    verification = {
        "isolated_index_replay": "matched_each_merged_tree",
        "credential_pattern_scan": "passed", "patch_digests": "matched_pinned_bytes",
        "code_blobs_scanned": sum(len(record["paths"]) for record in patches),
    }
    # Manifest key order is part of each previously issued SHA-256.
    guides = {"31-36": library_note, "32-39": merged_astra_note, "34-41-merged": merged_exhibition_note}
    if series in guides:
        for record in older:
            record["separate_bundle"] = prerequisite_bundle(record["pull_request"])
        last = prefix[-1].pr
        verification["prerequisite_replay"] = f"verified_26_through_{last}_with_successors"
        if series in {"32-39", "34-41-merged"}:
            verification["pr38_settings"] = "matched_reviewed_project_defaults_only"
        manifest.update(
            transfer_requires_fresh_user_authorization=True,
            receiver_contacted=False, receiver_changes=0, native_changes=0, github_writes=0,
            optional_prerequisites={"range": f"26-{last}", "not_included": True, "patches": older},
            verification=verification,
        )
        return finish_bundle(relative, target, payloads, manifest, guides[series](patches), apply=apply)

    manifest.update(verification=verification, receiver_contacted=False, native_changes=0, github_writes=0)
    if older:
        manifest["optional_prerequisites"] = {
            "series": "26-28", "patches": older,
        }
        manifest["verification"]["prerequisite_replay"] = "matched_each_merged_tree"
    return finish_bundle(relative, target, payloads, manifest, handoff_note(manifest), apply=apply)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Local sender checkout")
    parser.add_argument("--series", choices=SERIES, default="26-28",
                        help="Use 34-41-merged for eight merges; 34-41 retains the held #41 snapshot (default: 26-28)")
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
