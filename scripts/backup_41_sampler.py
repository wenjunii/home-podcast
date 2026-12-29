"""Create or verify an offline, same-root playback mirror of one approved sampler."""
import argparse
import json
from pathlib import Path
import re
import shutil
import tempfile

from home_podcast import private_handoff as h
from scripts.prepare_41_sampler_rehearsal import AUDIENCE, source_sampler

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = "work/private-handoffs"
FORMAT = "recovered-homes-sampler-backup-v1"


def valid_label(label):
    h.require(isinstance(label, str) and re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", label), "Invalid label")
    return h.safe_name(label)


def selection(root, label, approval_sha):
    folder = f"{AUDIENCE}/{valid_label(label)}"
    approval = h.checked_path(root, folder + "/live-approval.json")
    h.require(h.sha(approval) == approval_sha, "Use the exact live approval record")
    reviewed = h.read(approval)
    toe, playlist, manifest, plans, verified = source_sampler(root, label)
    report = h.checked_path(root, folder + "/verification.json")
    h.require(reviewed["live_review"] == "approved_by_user" and reviewed["profile"] == "3080_safe"
              and reviewed["native_receipt_sha256"] == verified[report]
              and reviewed["toe_sha256"] == verified[toe] and reviewed["playlist_sha256"] == verified[playlist]
              and reviewed["listening_receipt_sha256"] == manifest["approved_listening_receipt_sha256"]
              and reviewed["stories"] == manifest["story_count"] and reviewed["duration_ms"] == manifest["duration_ms"],
              "Approval does not describe this sampler")
    # source_sampler checks the parent projects too. Never include their native files.
    files = {p.relative_to(root).as_posix(): sha for p, sha in verified.items() if p.parent == toe.parent}
    files[folder + "/live-approval.json"] = approval_sha
    seeds = {plan["controller_module"] for plan in plans.values()}
    seeds.update((h.RUNTIME_41[1], "touchdesigner/show_control_callbacks.py",
                  "touchdesigner/storytelling_playlist_sequencer.py", "touchdesigner/podcast_sequencer.py"))
    for name in sorted(h.runtime_closure(root, seeds) |
                       {folder + "/START-HERE.md", "LICENSE", "storytelling.real-december.json"}):
        files[name] = h.sha(h.checked_path(root, name))
    return dict(format=FORMAT, label=label, restore_root=str(root), files=files)


def verify(bundle, expected=None, *, manifest_sha=None):
    manifest = h.checked_path(bundle, "manifest.json")
    if manifest_sha is not None:
        h.require(h.sha(manifest) == manifest_sha, "Sampler manifest does not match the saved digest")
    body = h.read(manifest)
    h.require(body.get("format") == FORMAT and (expected is None or body == expected), "Backup manifest changed")
    folder = f"{AUDIENCE}/{valid_label(body['label'])}"
    files = body["files"]
    approval_key = folder + "/live-approval.json"
    h.require(approval_key in files and folder + "/playlist.json" in files and
              len([k for k in files if k.endswith(".toe")]) == 1, "Missing sampler playback records")
    total = 0
    for name, digest in files.items():
        path = h.checked_path(bundle, "project/" + h.safe_name(name))
        h.require(path.is_file() and h.sha(path) == digest, "Missing or altered playback file")
        h.scan(path, name)
        total += path.stat().st_size
    return dict(files=len(files), bytes=total, manifest_sha256=h.sha(bundle / "manifest.json"),
                approval_sha256=files[approval_key], verified=True)


def backup(root, label, name, approval_sha, *, apply=False):
    target = h.checked_path(root, f"{BACKUPS}/{valid_label(name)}")
    h.require(not target.exists(), "Choose an unused backup label")
    body = selection(root, label, approval_sha)
    for key in body["files"]:
        h.scan(h.checked_path(root, key), key)
    if not apply:
        return dict(files=len(body["files"]), writes=0)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="sampler-copy-") as tmp:
        stage = Path(tmp) / "bundle"
        for key in body["files"]:
            dest = h.checked_path(stage, "project/" + key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(h.checked_path(root, key), dest)
        (stage / "project" / AUDIENCE / label / "runtime").mkdir()
        (stage / "manifest.json").write_bytes(h.canonical(body))
        (stage / "RESTORE.txt").write_text(
            "Private 3080 playback only. Verify the manifest before restoring.\n"
            "Restore the project/ tree at the original restore_root in manifest.json.\n"
            "Preserve relative paths. Compare existing files first; never overwrite other editions.\n"
            "Do not open the TOE from this mirror: native bindings use absolute paths.\n"
            "Requires TouchDesigner 2025.32820 and the existing licensed renderer environment.\n"
            f"See project/{AUDIENCE}/{label}/START-HERE.md.\n", encoding="utf-8")
        verify(stage, body)
        h.require(not target.exists(), "Backup destination already exists")
        stage.rename(target)
    return verify(target, body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True)
    parser.add_argument("--label")
    parser.add_argument("--approval-sha256")
    parser.add_argument("--manifest-sha256", help="Compare the backup to a saved digest during --verify")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true")
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        result = verify(h.checked_path(ROOT, f"{BACKUPS}/{valid_label(args.backup)}"),
                        manifest_sha=args.manifest_sha256)
    else:
        if args.manifest_sha256 is not None or not args.label or not args.approval_sha256:
            parser.error("Preview and creation require --label and --approval-sha256, not --manifest-sha256")
        result = backup(ROOT, args.label, args.backup, args.approval_sha256, apply=args.apply)
    print(json.dumps(result, indent=2))
