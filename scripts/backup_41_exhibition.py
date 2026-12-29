"""Add a small, independently verifiable exhibition layer to the private .41 mirror."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile


BASE = "show-41-2026-11-24"
BASE_SHA = "e57107e639ad2b611c4ead5f1ba4d8d0ec22559bbda27f7afa2d9b4a527684f0"
LABEL = "exhibition-136-3080-v1"
EDITION = "work/storytelling-real-december/audience-index/" + LABEL
PROJECT = "recovered-exhibition-1.toe"
MARKER = "storytelling.real-december.json"
FORMAT = "recovered-homes-exhibition-layer-v1"
EDITOR_FILES = {PROJECT, "exhibition_41_controller.py", "exhibition_41.py", "playlist.json", "START-HERE.md"}
PAYLOAD = {MARKER} | {EDITION + "/" + name for name in EDITOR_FILES | {"verification.json", "live-approval.json"}}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked(root, name):
    # All names are constants or taken from the digest-pinned parent inventory.
    path = Path(root).absolute() / name
    require(path.resolve(strict=True) == path and path.is_file() and path.is_relative_to(Path(root).absolute()),
            "A required file is missing or redirected")
    return path


def digest(path):
    result = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def parent_files(base):
    manifest = checked(base, "backup-manifest.json")
    require(digest(manifest) == BASE_SHA, "Supply the original approved .41 mirror alongside this layer")
    return {r["path"]: r["sha256"] for r in read(manifest)["portable_project_files"]}


def inventory(root, parent, approval_sha):
    files = {name: digest(checked(root, name)) for name in sorted(PAYLOAD)}
    prefix = EDITION + "/"
    require(files[prefix + "live-approval.json"] == approval_sha, "Missing or changed live approval")
    approval = read(root / prefix / "live-approval.json")
    require(approval["live_review"] == "approved_by_user" and approval["edition"] == LABEL
            and approval["profile"] == "3080_safe" and approval["recordings"] == 136
            and approval["distinct_histories"] == 135
            and approval["toe_sha256"] == files[prefix + PROJECT]
            and approval["native_receipt_sha256"] == files[prefix + "verification.json"]
            and approval["playlist_sha256"] == files[prefix + "playlist.json"],
            "Wrong project, receipt or approval scope")
    receipt = read(root / prefix / "verification.json")
    require(receipt["files"] == {name: files[prefix + name] for name in EDITOR_FILES}
            and receipt["project"] == prefix + PROJECT and receipt["native"]["build"] == "2025.32820",
            "Approved playback files changed")
    playlist = read(root / prefix / "playlist.json")
    require(playlist["source_playlist_sha256"] == approval["source_playlist_sha256"] in parent.values()
            and len(playlist["cards"]) == 136 and len({c["source"] for c in playlist["cards"]}) == 135
            and len(playlist["audio"]) == len(playlist["plans"]) == 3,
            "Wrong source playlist or exhibition clock")
    for key, name in playlist["audio"].items():
        require(parent[name] == playlist["audio_sha256"][key], "Mismatched shared audio")
    for plan in playlist["plans"].values():
        require(parent[plan["path"]] == plan["sha256"], "Mismatched shared visuals")
    return files


def verify(bundle, base, expected=None, approval_sha=None, *, manifest_sha=None):
    """Standalone restore check: never execute anything from the backup payload."""
    manifest = checked(bundle, "manifest.json")
    if manifest_sha is not None:
        require(digest(manifest) == manifest_sha, "Exhibition manifest does not match the saved digest")
    record = read(manifest)
    require(record["format"] == FORMAT and record["base"] == BASE and record["base_sha256"] == BASE_SHA
            and record["edition"] == LABEL and (expected is None or record == expected), "Wrong layer")
    parent = parent_files(base)
    files = inventory(bundle / "project", parent, approval_sha or record["approval_sha256"])
    require(files == record["files"] and record["approval_sha256"] == files[EDITION + "/live-approval.json"]
            and digest(checked(bundle, "verify_exhibition.py")) == record["verifier_sha256"]
            and digest(checked(bundle, "RESTORE.txt")) == record["instructions_sha256"],
            "Exhibition backup changed")
    for name, checksum in parent.items():
        require(digest(checked(base, name)) == checksum, "An asset in the shared .41 backup changed")
    return {"verified": True, "base_files": len(parent), "layer_files": len(files),
            "payload_bytes": sum((bundle / "project" / name).stat().st_size for name in files),
            "manifest_sha256": digest(manifest), "approval_sha256": record["approval_sha256"]}


def backup(root, name, approval_sha, *, apply=False):
    from home_podcast import private_handoff as h
    from scripts.backup_41_sampler import valid_label, BACKUPS

    base = h.checked_path(root, BACKUPS + "/" + BASE)
    target = h.checked_path(root, BACKUPS + "/" + valid_label(name))
    require(not target.exists(), "Choose a fresh backup name")
    parent = parent_files(base)
    files = inventory(root, parent, approval_sha)
    for path in files:
        h.scan(h.checked_path(root, path), path)
    seeds = {"touchdesigner/show_control_callbacks.py", "touchdesigner/storytelling_playlist_sequencer.py",
             "touchdesigner/podcast_sequencer.py"}
    for plan in read(root / EDITION / "playlist.json")["plans"].values():
        data = read(h.checked_path(root, plan["path"]))
        seeds.update([data["controller_module"], data["sequencer_module"]])
    for path in h.runtime_closure(root, seeds) | {k for k in parent if k.endswith(".wav") or k.endswith("-visual-scenes.json")}:
        require(digest(h.checked_path(root, path)) == parent[path], "Active .41 dependency differs from backup")
    if not apply:
        return {"layer_files": len(files), "base_files": len(parent), "copied_wavs": 0, "writes": 0}
    with tempfile.TemporaryDirectory(dir=target.parent, prefix="exhibition-copy-") as temp:
        stage = Path(temp) / "layer"
        for path in files:
            dest = h.checked_path(stage, "project/" + path)
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(h.checked_path(root, path), dest)
        (stage / "project" / EDITION / "runtime").mkdir()
        shutil.copyfile(Path(__file__), stage / "verify_exhibition.py")
        (stage / "RESTORE.txt").write_text(
            f"Keep this private layer beside {BASE}. Neither folder is a replacement for the other.\n"
            "From this folder run: py -3.10 -B verify_exhibition.py\n"
            "Compare the printed manifest digest with the original handoff receipt. Stop on any mismatch.\n"
            f"Restore the shared .41 playback files to their original paths under {root} first.\n"
            "Then restore project/ relative to that same root, including the empty runtime directory.\n"
            "Compare existing files first, never overwrite edits. Do not run a .toe from this backup.\n"
            f"Open {EDITION}/{PROJECT} on the 3080 with TouchDesigner 2025.32820 and the existing licensed renderer.\n"
            "No model installations, caches, active runtime state or credentials are supplied.\n", encoding="utf-8")
        record = dict(format=FORMAT, base=BASE, base_sha256=BASE_SHA, edition=LABEL,
                      files=files, approval_sha256=approval_sha, verifier_sha256=digest(stage / "verify_exhibition.py"),
                      instructions_sha256=digest(stage / "RESTORE.txt"))
        (stage / "manifest.json").write_bytes(h.canonical(record))
        for item in ("manifest.json", "RESTORE.txt", "verify_exhibition.py"):
            h.scan(stage / item, item)
        result = verify(stage, base, record, approval_sha)
        require(not target.exists(), "Backup already exists")
        stage.rename(target)
    return result


if __name__ == "__main__":
    here = Path(__file__).resolve()
    if here.name == "verify_exhibition.py":
        result = verify(here.parent, here.parent.parent / BASE)
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--name", default=LABEL)
        parser.add_argument("--approval-sha256", help="Digest of the exact user-approved live receipt")
        parser.add_argument("--manifest-sha256", help="Compare the backup to a saved digest during --verify")
        action = parser.add_mutually_exclusive_group()
        action.add_argument("--apply", action="store_true")
        action.add_argument("--verify", action="store_true", help="Check both the exhibition and its .41 parent")
        args = parser.parse_args()
        if args.verify:
            from scripts.backup_41_sampler import BACKUPS, valid_label
            from touchdesigner.exhibition_monitor import APPROVAL

            folder = here.parents[1] / BACKUPS
            result = verify(folder / valid_label(args.name), folder / BASE,
                            approval_sha=args.approval_sha256 or APPROVAL, manifest_sha=args.manifest_sha256)
        else:
            if args.manifest_sha256 is not None or not args.approval_sha256:
                parser.error("Preview and creation require --approval-sha256, not --manifest-sha256")
            result = backup(here.parents[1], args.name, args.approval_sha256, apply=args.apply)
    print(json.dumps(result, indent=2))
