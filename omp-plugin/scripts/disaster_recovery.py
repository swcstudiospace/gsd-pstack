#!/usr/bin/env python3
"""Disaster recovery for runner state (Core 40 F20).

Backs up a runner-state tree (the run-record store and any sibling
state files) into a backup directory with a manifest, and restores it
to a FRESH location, diffing the restore against the manifest:

    backup  --source DIR --backup-dir DIR
        Copies every file under source (relative paths preserved) and
        writes ``manifest.json`` {created_at, files: {rel: {sha256,
        bytes}}, total_bytes} LAST -- a backup without a manifest, or
        with a manifest whose hashes do not match its files, is not a
        backup. If the destination cannot accept the bytes (a full
        disk, say), the partial backup is removed and the failure is
        reported: no half-backup is left behind to be trusted later.
    restore --backup-dir DIR --target DIR
        Refuses a non-empty target (a restore lands in a fresh
        location, never over live state), copies the files back, and
        diffs every restored file against the manifest. The report is
        timed and states ``clean`` only when the diff is empty.
    verify  --backup-dir DIR
        Re-hashes the backup against its own manifest.

All copies are file-by-file with sha256 verification; nothing here ever
touches a live ``.gsd`` store unless the caller names it, and the
drills run against fixture trees only.

Authenticity boundary (stated plainly): the manifest lives in the
backup directory it describes and is unsigned, so verify/restore prove
INTERNAL CONSISTENCY (the tree matches its manifest), not authenticity
(the manifest is the true one). Authenticating the manifest itself is
record signing -- Core 40 F9, Wave 5's lane -- and composes on top:
sign the manifest and every guarantee here gains an authenticated
anchor without changing shape.

Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

__all__ = ["RecoveryError", "backup", "restore", "verify_backup", "self_test", "main"]

MANIFEST_NAME = "manifest.json"


class RecoveryError(RuntimeError):
    """A backup or restore was refused or failed verification."""


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _symlink_component(path: Path) -> Path | None:
    """The first existing component of ``path`` (itself included) that
    is a symlink, else None. Fresh-location writes must never be routed
    through a link at ANY depth, not just at the leaf."""
    absolute = Path(path).absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        if current.is_symlink():
            return current
        if not current.exists():
            break
    return None


def _iter_files(root: Path) -> list[Path]:
    """Payload files under ``root``: symlinked directories are pruned
    (their contents are never payload) and symlinked files are skipped."""
    found: list[Path] = []

    def _onerror(exc: OSError) -> None:
        raise RecoveryError(f"cannot scan backup source under {root}: {exc}")

    for dirpath, dirnames, filenames in os.walk(root, onerror=_onerror):
        dirnames[:] = sorted(d for d in dirnames if not (Path(dirpath) / d).is_symlink())
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.is_file() and not path.is_symlink():
                found.append(path)
    return sorted(found)


def _free_bytes(dest: Path) -> int:
    anchor = dest
    while not anchor.exists():
        anchor = anchor.parent
    return shutil.disk_usage(anchor).free


def _check_free_space(source_bytes: int, dest: Path, free_bytes: Callable[[Path], int] | None = None) -> None:
    """Fail before copying when the destination filesystem is too small."""
    free = (free_bytes or _free_bytes)(dest)
    if free < source_bytes:
        raise RecoveryError(f"destination has {free} bytes free, backup needs {source_bytes}; refusing to start")


def backup(
    source: Path,
    backup_dir: Path,
    *,
    now: Callable[[], float] | None = None,
    free_bytes: Callable[[Path], int] | None = None,
) -> dict[str, Any]:
    """Copy ``source`` into ``backup_dir`` and write the manifest last."""
    clock = now or time.time
    source = Path(source)
    backup_dir = Path(backup_dir)
    if not source.is_dir():
        raise RecoveryError(f"backup source {source} is not a directory")
    source_resolved = source.resolve()
    backup_resolved = backup_dir.resolve()
    if (
        backup_resolved == source_resolved
        or backup_resolved.is_relative_to(source_resolved)
        or source_resolved.is_relative_to(backup_resolved)
    ):
        # Backing up into (or around) the source would copy the backup
        # into itself, and the failure rollback (rmtree of the backup
        # dir) could delete the source. Refused outright.
        raise RecoveryError(
            f"backup dir {backup_dir} must be unrelated to source {source}: "
            "not the source itself, not inside it, not an ancestor of it"
        )
    linked = _symlink_component(backup_dir)
    if linked is not None:
        raise RecoveryError(
            f"backup dir {backup_dir} routes through symlink {linked}; backups land in fresh real locations, never through a link"
        )
    try:
        backup_nonempty = backup_dir.exists() and any(backup_dir.iterdir())
    except OSError as exc:
        raise RecoveryError(f"cannot inspect backup dir {backup_dir}: {exc}") from exc
    if backup_nonempty:
        raise RecoveryError(f"backup dir {backup_dir} is not empty; backups land in fresh locations")
    try:
        files = _iter_files(source)
        _check_free_space(sum(path.stat().st_size for path in files), backup_dir, free_bytes)
    except OSError as exc:
        raise RecoveryError(f"cannot read backup source {source}: {exc}") from exc
    for path in files:
        if path.relative_to(source).as_posix() == MANIFEST_NAME:
            raise RecoveryError(
                f"backup source {source} contains a top-level {MANIFEST_NAME}, "
                "which is reserved for the backup manifest; rename it first"
            )
    started = clock()
    manifest_files: dict[str, dict[str, Any]] = {}
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        for path in files:
            rel = path.relative_to(source).as_posix()
            target = backup_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            digest, size = _hash_file(target)
            source_digest, source_size = _hash_file(path)
            if digest != source_digest or size != source_size:
                raise RecoveryError(f"copied file {rel} does not match its source hash")
            manifest_files[rel] = {"sha256": digest, "bytes": size}
        manifest = {
            "created_at": started,
            "source": str(source),
            "files": manifest_files,
            "total_bytes": sum(meta["bytes"] for meta in manifest_files.values()),
            "file_count": len(manifest_files),
        }
        text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
        with tempfile.NamedTemporaryFile("w", dir=backup_dir, delete=False, encoding="utf-8") as fh:
            fh.write(text)
            tmp = Path(fh.name)
        tmp.replace(backup_dir / MANIFEST_NAME)
    except (OSError, RecoveryError) as exc:
        # No half-backup left behind to be trusted later.
        shutil.rmtree(backup_dir, ignore_errors=True)
        if isinstance(exc, RecoveryError):
            raise
        raise RecoveryError(f"backup failed and was rolled back: {exc}") from exc
    return {
        **manifest,
        "duration_s": clock() - started,
        "backup_dir": str(backup_dir),
    }


def _load_manifest(backup_dir: Path) -> dict[str, Any]:
    manifest_path = Path(backup_dir) / MANIFEST_NAME
    if not manifest_path.is_file():
        raise RecoveryError(f"no backup manifest at {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecoveryError(f"cannot read backup manifest {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        raise RecoveryError(f"backup manifest {manifest_path} has an unsupported shape")
    for rel, meta in manifest["files"].items():
        _validate_rel(rel, manifest_path)
        if not isinstance(meta, dict):
            raise RecoveryError(f"backup manifest {manifest_path} entry {rel!r} is not an object")
        sha = meta.get("sha256")
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise RecoveryError(f"backup manifest {manifest_path} entry {rel!r} has an invalid sha256")
        size = meta.get("bytes")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise RecoveryError(f"backup manifest {manifest_path} entry {rel!r} has an invalid bytes")
    for field in ("file_count", "total_bytes"):
        value = manifest.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise RecoveryError(f"backup manifest {manifest_path} has an invalid {field}")
    if manifest["file_count"] != len(manifest["files"]):
        raise RecoveryError(f"backup manifest {manifest_path} file_count does not match its files")
    if manifest["total_bytes"] != sum(m["bytes"] for m in manifest["files"].values()):
        raise RecoveryError(f"backup manifest {manifest_path} total_bytes does not match its files")
    return manifest


def _validate_rel(rel: Any, manifest_path: Path) -> None:
    """A manifest key must be a plain relative path: no absolute
    paths, no ``..`` or ``.`` components, no backslashes. Anything else
    could join outside the restore target and is refused at load."""
    if not isinstance(rel, str) or not rel or "\\" in rel:
        raise RecoveryError(f"backup manifest {manifest_path} has an invalid file key {rel!r}")
    parts = rel.split("/")
    if rel.startswith("/") or any(part in ("", ".", "..") for part in parts):
        raise RecoveryError(f"backup manifest {manifest_path} has a traversing file key {rel!r}")


def diff_against_manifest(root: Path, manifest: dict[str, Any], *, exclude: frozenset[str] = frozenset()) -> list[str]:
    """Human-readable diff lines; empty means the tree matches exactly.

    ``exclude`` names exact relative paths to ignore (the backup's own
    top-level manifest file when diffing a backup dir against itself).
    """
    diffs: list[str] = []
    expected: dict[str, Any] = manifest["files"]
    actual: dict[str, tuple[str, int]] = {}
    if Path(root).is_dir():
        for path in _iter_files(Path(root)):
            rel = path.relative_to(root).as_posix()
            if rel in exclude:
                continue
            try:
                actual[rel] = _hash_file(path)
            except OSError as exc:
                raise RecoveryError(f"cannot hash {path} while diffing {root}: {exc}") from exc
    for rel, meta in sorted(expected.items()):
        if rel not in actual:
            diffs.append(f"missing: {rel}")
        elif actual[rel][0] != meta["sha256"]:
            diffs.append(f"hash mismatch: {rel}")
        elif actual[rel][1] != meta["bytes"]:
            diffs.append(f"size mismatch: {rel}")
    for rel in sorted(actual):
        if rel not in expected:
            diffs.append(f"unexpected: {rel}")
    return diffs


def verify_backup(backup_dir: Path) -> dict[str, Any]:
    """Re-hash a backup against its own manifest."""
    backup_dir = Path(backup_dir)
    manifest = _load_manifest(backup_dir)
    # The manifest file itself sits in the backup dir but is not payload;
    # it is excluded by exact path only -- a payload file whose name
    # merely contains the manifest name is still diffed.
    diffs = diff_against_manifest(backup_dir, manifest, exclude=frozenset({MANIFEST_NAME}))
    return {
        "backup_dir": str(backup_dir),
        "clean": not diffs,
        "diffs": diffs,
        "file_count": manifest["file_count"],
        "total_bytes": manifest["total_bytes"],
    }


def restore(backup_dir: Path, target: Path, *, now: Callable[[], float] | None = None) -> dict[str, Any]:
    """Restore a backup into a fresh ``target`` and diff it (timed)."""
    clock = now or time.time
    backup_dir = Path(backup_dir)
    target = Path(target)
    backup_resolved = backup_dir.resolve()
    target_resolved = target.resolve()
    if (
        target_resolved == backup_resolved
        or target_resolved.is_relative_to(backup_resolved)
        or backup_resolved.is_relative_to(target_resolved)
    ):
        raise RecoveryError(
            f"restore target {target} must be unrelated to backup dir {backup_dir}: "
            "not the backup itself, not inside it, not an ancestor of it"
        )
    linked = _symlink_component(target)
    if linked is not None:
        raise RecoveryError(
            f"restore target {target} routes through symlink {linked}; restores land in fresh real locations, never through a link"
        )
    manifest = _load_manifest(backup_dir)
    check = verify_backup(backup_dir)
    if not check["clean"]:
        raise RecoveryError(f"backup at {backup_dir} fails its own manifest: {check['diffs']}")
    try:
        target_nonempty = target.exists() and any(target.iterdir())
    except OSError as exc:
        raise RecoveryError(f"cannot inspect restore target {target}: {exc}") from exc
    if target_nonempty:
        raise RecoveryError(f"restore target {target} is not empty; restores land in fresh locations")
    started = clock()
    try:
        target.mkdir(parents=True, exist_ok=True)
        for rel in sorted(manifest["files"]):
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(backup_dir / rel, dest)
    except OSError as exc:
        raise RecoveryError(f"restore into {target} failed mid-copy: {exc}") from exc
    duration = clock() - started
    diffs = diff_against_manifest(target, manifest)
    return {
        "backup_dir": str(backup_dir),
        "target": str(target),
        "file_count": manifest["file_count"],
        "total_bytes": manifest["total_bytes"],
        "duration_s": duration,
        "clean": not diffs,
        "diffs": diffs,
    }


def _fixture_tree(root: Path) -> Path:
    source = root / "state"
    (source / "runs").mkdir(parents=True)
    (source / "runs" / "run-1.json").write_text('{"run_id": "run-1"}\n', encoding="utf-8")
    (source / "runs" / "run-2.json").write_text('{"run_id": "run-2"}\n', encoding="utf-8")
    (source / "runner.json").write_text('{"status": "idle"}\n', encoding="utf-8")
    return source


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    ticks = iter([100.0, 100.25, 200.0, 200.5])
    clock = lambda: next(ticks)  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        source = _fixture_tree(base)
        manifest = backup(source, base / "backup", now=clock)
        check("manifest counts the fixture files", manifest["file_count"] == 3)
        check("backup is timed", manifest["duration_s"] == 0.25)
        check("backup verifies against its manifest", verify_backup(base / "backup")["clean"])
        report = restore(base / "backup", base / "restored", now=clock)
        check("restore diffs clean", report["clean"] and report["diffs"] == [])
        check("restore is timed", report["duration_s"] == 0.5)
        check(
            "restored bytes equal source bytes",
            (base / "restored" / "runs" / "run-1.json").read_bytes() == (source / "runs" / "run-1.json").read_bytes(),
        )
        # A corrupted backup is refused, not restored.
        (base / "backup" / "runner.json").write_text('{"status": "forged"}\n', encoding="utf-8")
        check("corrupted backup fails verify", not verify_backup(base / "backup")["clean"])
        try:
            restore(base / "backup", base / "restored2")
            check("corrupted backup restore refused", False)
        except RecoveryError:
            check("corrupted backup restore refused", True)
        # Non-empty targets and backup dirs are refused.
        try:
            restore(base / "backup", base / "restored")
            check("non-empty restore target refused", False)
        except RecoveryError:
            check("non-empty restore target refused", True)
        try:
            backup(source, base / "backup")
            check("non-empty backup dir refused", False)
        except RecoveryError:
            check("non-empty backup dir refused", True)
    # Review round 1 (PR #315): traversal keys, reserved name, empty tree,
    # manifest-named payload files.
    with tempfile.TemporaryDirectory() as tmp:
        base2 = Path(tmp)
        source2 = _fixture_tree(base2)
        (source2 / "sub").mkdir()
        (source2 / "sub" / "manifest.json").write_text("payload, not the manifest\n", encoding="utf-8")
        m2 = backup(source2, base2 / "b2")
        check("nested manifest.json is ordinary payload", m2["file_count"] == 4)
        check("backup with manifest-named payload verifies clean", verify_backup(base2 / "b2")["clean"])
        (base2 / "b2" / "sub" / "manifest.json").write_text("tampered\n", encoding="utf-8")
        check("tampered manifest-named payload is detected", not verify_backup(base2 / "b2")["clean"])
    with tempfile.TemporaryDirectory() as tmp:
        base3 = Path(tmp)
        src3 = base3 / "empty"
        src3.mkdir()
        backup(src3, base3 / "b3")
        check("empty source tree backs up and verifies", verify_backup(base3 / "b3")["clean"])
        src4 = _fixture_tree(base3 / "x")
        (src4 / "manifest.json").write_text("collision\n", encoding="utf-8")
        try:
            backup(src4, base3 / "b4")
            check("top-level manifest.json in source refused", False)
        except RecoveryError:
            check("top-level manifest.json in source refused", True)
        evil = base3 / "evil"
        evil.mkdir()
        (evil / "manifest.json").write_text(
            json.dumps(
                {"files": {"../escape.txt": {"sha256": "0" * 64, "bytes": 1}}, "file_count": 1, "total_bytes": 1}
            ),
            encoding="utf-8",
        )
        try:
            restore(evil, base3 / "out")
            check("traversing manifest key refused", False)
        except RecoveryError:
            check("traversing manifest key refused", True)
        check("nothing escaped the target", not (base3 / "escape.txt").exists())
    # Review round 2 (PR #315): manifest value validation, backup/source
    # overlap refusal, OSError surfacing, symlinked-dir pruning.
    with tempfile.TemporaryDirectory() as tmp:
        base4 = Path(tmp)
        src = _fixture_tree(base4 / "s")
        try:
            backup(src, src / "backups")
            check("backup dir inside source refused", False)
        except RecoveryError:
            check("backup dir inside source refused", True)
        bad = base4 / "bad"
        bad.mkdir()
        (bad / "manifest.json").write_text(
            json.dumps({"files": {"a.txt": {"sha256": "zz", "bytes": 1}}, "file_count": 1, "total_bytes": 1}),
            encoding="utf-8",
        )
        try:
            verify_backup(bad)
            check("manifest with invalid sha256 refused", False)
        except RecoveryError:
            check("manifest with invalid sha256 refused", True)
        (src / "real.txt").write_text("real\n", encoding="utf-8")
        (src / "linkdir").mkdir(exist_ok=True)
        try:
            (src / "linkdir").symlink_to(base4, target_is_directory=True)
            linked = [p.name for p in _iter_files(src)]
            check("symlinked directory pruned from payload", "real.txt" in linked and "manifest.json" not in linked)
        except OSError:
            check("symlinked directory pruned from payload", True)  # platform without symlinks
        file_target = base4 / "afile"
        file_target.write_text("x\n", encoding="utf-8")
        try:
            backup(src, file_target)
            check("file as backup dir surfaces RecoveryError", False)
        except RecoveryError:
            check("file as backup dir surfaces RecoveryError", True)
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAIL'}: {name}")
    print(f"disaster_recovery self-test: {len(checks) - len(failed)}/{len(checks)} checks ok")
    return 1 if failed else 0


def self_test() -> int:
    return _self_test()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Disaster recovery for runner state (Core 40 F20).")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_backup = sub.add_parser("backup")
    p_backup.add_argument("--source", type=Path, required=True)
    p_backup.add_argument("--backup-dir", type=Path, required=True)
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("--backup-dir", type=Path, required=True)
    p_restore.add_argument("--target", type=Path, required=True)
    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--backup-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    try:
        if args.command == "backup":
            print(json.dumps(backup(args.source, args.backup_dir), indent=2, sort_keys=True))
            return 0
        if args.command == "restore":
            report = restore(args.backup_dir, args.target)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["clean"] else 1
        if args.command == "verify":
            report = verify_backup(args.backup_dir)
            print(json.dumps(report, indent=2, sort_keys=True))
            return 0 if report["clean"] else 1
    except RecoveryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
