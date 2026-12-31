#!/usr/bin/env python3
"""Phase-boundary state snapshots for Core (Core 40 F30, stdlib only).

At a phase boundary a run's state is worth freezing exactly: the run
record, its state directory and the phase artefacts it produced. A
snapshot copies every file under a source directory into a snapshot
store with a manifest of per-file sha256 digests; a restore writes the
snapshot back so the target tree is *byte-equal* to the boundary --
files changed since are rewritten, files added since are removed,
files deleted since are recreated -- and the restore is verified
against the manifest before it is reported.

Data shape (named first)
------------------------
Store layout::

    <store>/<name>/manifest.json   {"name", "phase", "created_at",
                                     "files": {relpath: {"sha256", "size"}}}
    <store>/<name>/files/<relpath> the copied bytes

Rules
-----
* The source tree is read, never modified, by ``snapshot``.
* Symlinks in the source are refused (a snapshot must be plain bytes).
* ``restore`` refuses a target inside the snapshot store and a store
  inside the target (no recursive copies of oneself).
* ``verify`` re-hashes the target against the manifest and reports
  ``byte_equal`` plus the differing paths; it writes nothing.
* Integrity model: the manifest detects drift and accidental
  corruption. The store is trusted archival media -- whoever can
  rewrite the store can rewrite manifest and bytes together, so a
  snapshot is evidence of the boundary, not a signature over it.
  Store entries that are symlinks are refused at restore time.
* A restore is a whole-state rollback of the target tree: if the
  tree holds run records or a run-deps file, they roll back with
  everything else, exactly as they stood at the boundary.

This module snapshots state directories; it never writes run records
(run records inside a snapshotted tree are copied as bytes, like any
other file -- restoring them is a state restore, and the runner's
single-writer rule governs record *mutation*, not archival copies).

Usage:
    phase_snapshot.py snapshot --source DIR --store DIR --name NAME [--phase P]
    phase_snapshot.py restore  --store DIR --name NAME --target DIR
    phase_snapshot.py verify   --store DIR --name NAME --target DIR
    phase_snapshot.py --self-test

Exit codes: 0 ok / byte-equal, 1 not byte-equal or refused, 2 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_FILES = 10_000
MAX_BYTES = 512 * 1024 * 1024


class SnapshotError(ValueError):
    """The snapshot or restore was refused."""


_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


def _check_name(name: str) -> str:
    """A snapshot name is one plain path segment, never a path."""
    if not _NAME_RE.match(name) or name in (".", "..") or ".." in name.split("."):
        raise SnapshotError(f"invalid snapshot name: {name!r}")
    return name


def _check_rel(rel: str) -> str:
    """A manifest relpath stays inside its tree: relative, no ``..``."""
    parts = Path(rel).parts
    if Path(rel).is_absolute() or not parts or any(part in ("..", "") for part in parts):
        raise SnapshotError(f"manifest relpath escapes its tree: {rel!r}")
    return rel


def _hash(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _tree_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise SnapshotError(f"symlink in snapshot tree: {path}")
        if path.is_file():
            files.append(path)
    if len(files) > MAX_FILES:
        raise SnapshotError(f"tree holds more than {MAX_FILES} files")
    return files


def _manifest_for(root: Path) -> dict[str, dict[str, Any]]:
    manifest: dict[str, dict[str, Any]] = {}
    total = 0
    for path in _tree_files(root):
        digest, size = _hash(path)
        total += size
        if total > MAX_BYTES:
            raise SnapshotError(f"tree exceeds {MAX_BYTES} bytes")
        manifest[path.relative_to(root).as_posix()] = {"sha256": digest, "size": size}
    return manifest


def snapshot(source: Path, store: Path, name: str, phase: str | None = None) -> dict[str, Any]:
    """Copy ``source`` into ``store/name`` with a digest manifest."""
    _check_name(name)
    if not source.is_dir():
        raise SnapshotError(f"source is not a directory: {source}")
    dest = store / name
    if dest.exists() or dest.is_symlink():
        raise SnapshotError(f"snapshot already exists: {name}")
    if store.resolve().is_relative_to(source.resolve()) or source.resolve().is_relative_to(store.resolve()):
        raise SnapshotError("source and store must not contain one another")
    manifest = _manifest_for(source)
    files_dir = dest / "files"
    files_dir.mkdir(parents=True)
    try:
        for rel in manifest:
            target = files_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / rel, target)
        copied = _manifest_for(files_dir)
        if copied != manifest:
            raise SnapshotError("copied bytes do not match the manifest; snapshot discarded")
    except (OSError, SnapshotError):
        shutil.rmtree(dest, ignore_errors=True)
        raise
    record = {
        "name": name,
        "phase": phase,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": manifest,
    }
    (dest / "manifest.json").write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return {"name": name, "phase": phase, "files": len(manifest), "bytes": sum(v["size"] for v in manifest.values())}


def _load_manifest(store: Path, name: str) -> dict[str, Any]:
    _check_name(name)
    path = store / name / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SnapshotError(f"cannot read snapshot manifest {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise SnapshotError(f"snapshot manifest is malformed: {path}")
    for rel, want in data["files"].items():
        _check_rel(str(rel))
        if (
            not isinstance(want, dict)
            or not isinstance(want.get("sha256"), str)
            or not isinstance(want.get("size"), int)
        ):
            raise SnapshotError(f"snapshot manifest entry is malformed: {rel!r}")
    return data


def verify(store: Path, name: str, target: Path) -> dict[str, Any]:
    """Compare ``target`` against the snapshot manifest; writes nothing."""
    manifest = _load_manifest(store, name)["files"]
    differing: list[str] = []
    if target.is_dir():
        current = _manifest_for(target)
    else:
        current = {}
    for rel, want in manifest.items():
        got = current.get(rel)
        if got is None or got["sha256"] != want["sha256"]:
            differing.append(rel)
    for rel in current:
        if rel not in manifest:
            differing.append(rel)
    return {"name": name, "byte_equal": not differing, "differing": sorted(differing)}


def restore(store: Path, name: str, target: Path) -> dict[str, Any]:
    """Restore the snapshot into ``target`` and verify byte-equality."""
    manifest = _load_manifest(store, name)
    files_dir = store / name / "files"
    # Pre-verify before any target byte changes: every stored file must
    # be a plain file confined to the snapshot's files dir (no symlink
    # components anywhere in its path) and hash-match the manifest. A
    # store that fails this refuses the restore with the target intact.
    files_root = files_dir.resolve()
    for rel, want in manifest["files"].items():
        stored = files_dir / rel
        if stored.is_symlink() or not stored.is_file():
            raise SnapshotError(f"snapshot store entry is not a plain file: {rel}")
        if not stored.resolve().is_relative_to(files_root):
            raise SnapshotError(f"snapshot store entry escapes the snapshot: {rel}")
        digest, _ = _hash(stored)
        if digest != want["sha256"]:
            raise SnapshotError(f"snapshot store entry does not match the manifest: {rel}")
    if target.resolve().is_relative_to(store.resolve()) or store.resolve().is_relative_to(target.resolve()):
        raise SnapshotError("target and store must not contain one another")
    target.mkdir(parents=True, exist_ok=True)
    wanted = set(manifest["files"])
    for path in _tree_files(target):
        rel = path.relative_to(target).as_posix()
        if rel not in wanted:
            path.unlink()
    for rel in sorted(wanted):
        dest = target / rel
        stored = files_dir / rel
        # A directory sitting where a file belongs (or a file sitting
        # where a directory belongs) is drift too: clear it, do not
        # fail halfway through the restore on it.
        if dest.is_dir() and not dest.is_symlink():
            shutil.rmtree(dest)
        parent = dest.parent
        while parent != target and parent.parent != parent:
            if parent.is_file() or parent.is_symlink():
                parent.unlink()
            parent = parent.parent
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stored, dest)
    # Drop directories left empty by removals, deepest first.
    for path in sorted((p for p in target.rglob("*") if p.is_dir()), reverse=True):
        if not any(path.iterdir()):
            path.rmdir()
    result = verify(store, name, target)
    return {"name": name, "restored_files": len(wanted), **result}


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        source = base / "state"
        (source / "sub").mkdir(parents=True)
        (source / "run.json").write_text('{"state": "running"}\n', encoding="utf-8")
        (source / "sub/phase.md").write_bytes(b"# phase\x00binary\xff\n")
        store = base / "snapshots"
        made = snapshot(source, store, "run-1-phase-2", phase="2")
        expect(made["files"] == 2, "snapshot records both files")
        expect(verify(store, "run-1-phase-2", source)["byte_equal"], "fresh snapshot verifies byte-equal")
        # Mutate every way: change, add, delete.
        (source / "run.json").write_text('{"state": "done"}\n', encoding="utf-8")
        (source / "extra.txt").write_text("added later\n", encoding="utf-8")
        (source / "sub/phase.md").unlink()
        drift = verify(store, "run-1-phase-2", source)
        expect(not drift["byte_equal"] and len(drift["differing"]) == 3, "verify names all three drifts")
        out = restore(store, "run-1-phase-2", source)
        expect(out["byte_equal"], "restore returns the tree to byte-equal")
        expect((source / "run.json").read_text(encoding="utf-8") == '{"state": "running"}\n', "changed file restored")
        expect(not (source / "extra.txt").exists(), "added file removed by restore")
        expect(
            (source / "sub/phase.md").read_bytes() == b"# phase\x00binary\xff\n",
            "deleted binary file restored byte-equal",
        )
        try:
            snapshot(source, store, "run-1-phase-2")
            expect(False, "a duplicate snapshot name is refused")
        except SnapshotError:
            expect(True, "a duplicate snapshot name is refused")
        for bad_name in ("../escape", "/abs", "a/b", ".."):
            try:
                snapshot(source, store, bad_name)
                expect(False, f"snapshot name {bad_name!r} is refused")
            except SnapshotError:
                expect(True, f"snapshot name {bad_name!r} is refused")
        # A directory where a wanted file belongs is drift, not a crash.
        (source / "run.json").unlink()
        (source / "run.json").mkdir()
        (source / "run.json/inner.txt").write_text("occupant\n", encoding="utf-8")
        out2 = restore(store, "run-1-phase-2", source)
        expect(out2["byte_equal"], "restore clears a directory occupying a file path")
        # A tampered manifest relpath is refused, never followed.
        tampered = json.loads((store / "run-1-phase-2/manifest.json").read_text(encoding="utf-8"))
        tampered["files"]["../../evil"] = {"sha256": "0" * 64, "size": 1}
        (store / "run-1-phase-2/manifest.json").write_text(json.dumps(tampered), encoding="utf-8")
        try:
            restore(store, "run-1-phase-2", source)
            expect(False, "a manifest relpath escaping the tree is refused")
        except SnapshotError:
            expect(True, "a manifest relpath escaping the tree is refused")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_snap = sub.add_parser("snapshot", help="snapshot a state directory at a phase boundary")
    p_snap.add_argument("--source", type=Path, required=True)
    p_snap.add_argument("--store", type=Path, required=True)
    p_snap.add_argument("--name", required=True)
    p_snap.add_argument("--phase", default=None)
    for cmd in ("restore", "verify"):
        p = sub.add_parser(cmd, help=f"{cmd} a snapshot against a target directory")
        p.add_argument("--store", type=Path, required=True)
        p.add_argument("--name", required=True)
        p.add_argument("--target", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    try:
        if args.command == "snapshot":
            result = snapshot(args.source, args.store, args.name, args.phase)
        elif args.command == "restore":
            result = restore(args.store, args.name, args.target)
        elif args.command == "verify":
            result = verify(args.store, args.name, args.target)
        else:
            parser.print_help()
            return 2
    except SnapshotError as exc:
        print(f"refused: {exc}")
        return 1
    print(json.dumps(result, indent=2))
    if args.command in ("restore", "verify") and not result["byte_equal"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
