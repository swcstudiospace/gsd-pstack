#!/usr/bin/env python3
"""Schema migrations for Core run records (Core 40 feature F12).

Data shapes
-----------
Run record
    A run record is a JSON object (a dict once parsed) such as the files
    the Core runner writes under .gsd/<tool>/runs/*.json: run_id, tool,
    status, prompt, selection, verdict and a "transitions" list. Its
    schema version is record.get("schema_version", 1) -- records written
    before versioning existed carry no stamp and are version 1.

MIGRATIONS
    An ordered registry mapping (from_version, to_version) ->
    (up_fn, down_fn). up_fn migrates a record from_version ->
    to_version; down_fn is its exact inverse (to_version ->
    from_version). The one registered step is v1 -> v2: up stamps
    "schema_version": 2 and "migrated_from": 1, and down removes exactly
    those two keys, so down(up(record)) == record for any v1 record and
    up(down(record)) == record for any record the up produced.

Store
    A store is a directory tree of *.json run records at any depth
    (e.g. a copy of a .gsd/ tree). Files that do not parse as JSON
    objects are not records; migrate_store copies them verbatim and
    lists them separately in its receipt.

migrate_store never writes into the source store and refuses to write
into an existing, identical or nested destination. Its receipt records
the direction, the starting version (or "mixed"), the target version,
and before/after record and transition counts with a reconciled flag
that is true only when both counts survive the migration unchanged.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 migration/reconciliation failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable


def record_version(record: dict[str, Any]) -> int:
    """The schema version of a run record (unstamped records are v1)."""
    version: object = record.get("schema_version", 1)
    if isinstance(version, bool) or not isinstance(version, int):
        raise ValueError(f"schema_version must be an integer, got {version!r}")
    return version


def _up_1_to_2(record: dict[str, Any]) -> dict[str, Any]:
    migrated = copy.deepcopy(record)
    migrated["schema_version"] = 2
    migrated["migrated_from"] = 1
    return migrated


def _down_2_to_1(record: dict[str, Any]) -> dict[str, Any]:
    migrated = copy.deepcopy(record)
    migrated.pop("schema_version", None)
    migrated.pop("migrated_from", None)
    return migrated


# Ordered registry: (from_version, to_version) -> (up_fn, down_fn).
_Step = Callable[[dict[str, Any]], dict[str, Any]]
MIGRATIONS: dict[tuple[int, int], tuple[_Step, _Step]] = {
    (1, 2): (_up_1_to_2, _down_2_to_1),
}


def migrate_record(record: dict[str, Any], target_version: int) -> dict[str, Any]:
    """A new dict: *record* migrated to *target_version*.

    Pure: the input is never mutated. Walks the MIGRATIONS chain one
    step at a time; raises ValueError naming the gap when no step
    exists toward the target.
    """
    if not isinstance(record, dict):
        raise ValueError(f"run record must be a JSON object, got {type(record).__name__}")
    current_version = record_version(record)
    migrated = copy.deepcopy(record)
    while current_version != target_version:
        step = 1 if target_version > current_version else -1
        next_version = current_version + step
        if step > 0:
            entry = MIGRATIONS.get((current_version, next_version))
            fn = entry[0] if entry else None
        else:
            entry = MIGRATIONS.get((next_version, current_version))
            fn = entry[1] if entry else None
        if fn is None:
            raise ValueError(
                f"no migration from version {current_version} to {next_version} "
                f"(gap in MIGRATIONS chain toward target version {target_version})"
            )
        migrated = fn(migrated)
        current_version = next_version
    return migrated


def _iter_json_files(store_path: Path) -> list[Path]:
    return sorted(p for p in Path(store_path).rglob("*.json") if p.is_file())


def _load_record(path: Path) -> dict[str, Any] | None:
    """The parsed JSON object at *path*, or None when it is not a record."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def store_counts(store_path: str | Path) -> dict[str, Any]:
    """{"records": int, "transitions": int, "by_version": {str: int}}.

    Transitions is the total length of every record's "transitions"
    list (records without one count 0). Files that do not parse as
    JSON objects are not records and are not counted.
    """
    records = 0
    transitions = 0
    by_version: dict[str, int] = {}
    for path in _iter_json_files(Path(store_path)):
        record = _load_record(path)
        if record is None:
            continue
        records += 1
        raw = record.get("transitions")
        transitions += len(raw) if isinstance(raw, list) else 0
        key = str(record_version(record))
        by_version[key] = by_version.get(key, 0) + 1
    return {"records": records, "transitions": transitions, "by_version": by_version}


def migrate_store(src: str | Path, dst: str | Path, target_version: int, receipt_path: str | Path) -> dict[str, Any]:
    """Copy store *src* to *dst*, migrating every record to *target_version*.

    Refuses (ValueError) when dst exists, when dst == src, or when dst
    is inside src. Non-record JSON files are copied verbatim and listed
    in the receipt's "verbatim". Writes the receipt JSON to
    *receipt_path* and returns it.
    """
    src = Path(src)
    dst = Path(dst)
    receipt_path = Path(receipt_path)
    if not src.is_dir():
        raise ValueError(f"source store {src} is not a directory")
    src_resolved = src.resolve()
    dst_resolved = dst.resolve()
    if dst.exists():
        raise ValueError(f"destination {dst} already exists; refusing to overwrite")
    if dst_resolved == src_resolved:
        raise ValueError("destination must differ from the source store")
    if src_resolved in dst_resolved.parents:
        raise ValueError(f"destination {dst} is inside the source store {src}")

    before = store_counts(src)
    versions = []
    for path in _iter_json_files(src):
        record = _load_record(path)
        if record is not None:
            versions.append(record_version(record))
    if versions and all(v == versions[0] for v in versions):
        from_version: int | str = versions[0]
    else:
        from_version = "mixed"
    if versions and all(v == target_version for v in versions):
        direction = "same"
    elif versions and all(v <= target_version for v in versions):
        direction = "up"
    elif versions and all(v >= target_version for v in versions):
        direction = "down"
    else:
        direction = "up" if target_version >= max(versions, default=target_version) else "down"

    files: list[str] = []
    verbatim: list[str] = []
    try:
        dst.mkdir(parents=True)
        for path in _iter_json_files(src):
            rel = path.relative_to(src)
            out = dst / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            record = _load_record(path)
            if record is None:
                shutil.copyfile(path, out)
                verbatim.append(rel.as_posix())
                continue
            migrated = migrate_record(record, target_version)
            out.write_text(json.dumps(migrated, indent=2) + "\n", encoding="utf-8")
            files.append(rel.as_posix())
    except Exception:
        shutil.rmtree(dst, ignore_errors=True)
        raise

    after = store_counts(dst)
    receipt = {
        "direction": direction,
        "from_version": from_version,
        "to_version": target_version,
        "records": after["records"],
        "transitions_before": before["transitions"],
        "transitions_after": after["transitions"],
        "reconciled": before["records"] == after["records"] and before["transitions"] == after["transitions"],
        "files": files,
        "verbatim": verbatim,
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def _store_digest(store: Path) -> str:
    digest = hashlib.sha256()
    for path in _iter_json_files(store):
        digest.update(path.relative_to(store).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _fixture_store(root: Path) -> dict[str, dict[str, Any]]:
    """Three records (two v1, one v2) plus one non-record .json file."""
    originals: dict[str, dict[str, Any]] = {
        "a.json": {
            "run_id": "run-a",
            "tool": "ci-ship",
            "status": "done",
            "prompt": "ship it",
            "selection": {"mode": "autonomous"},
            "verdict": "pass",
            "transitions": [{"seq": 1, "to": "selected"}, {"seq": 2, "to": "done"}],
        },
        "nested/b.json": {
            "run_id": "run-b",
            "tool": "workbook-select",
            "status": "blocked",
            "prompt": "pick one",
            "selection": {"mode": "autonomous"},
            "verdict": None,
            "transitions": [{"seq": 1, "to": "selected"}],
        },
        "c.json": {
            "run_id": "run-c",
            "tool": "ci-ship",
            "status": "done",
            "prompt": "already migrated",
            "selection": {"mode": "autonomous"},
            "verdict": "pass",
            "schema_version": 2,
            "migrated_from": 1,
            "transitions": [
                {"seq": 1, "to": "selected"},
                {"seq": 2, "to": "running"},
                {"seq": 3, "to": "done"},
            ],
        },
    }
    for rel, record in originals.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (root / "notes.json").write_text("{not a json object\n", encoding="utf-8")
    return originals


def self_test() -> int:
    checks = 0
    failures: list[str] = []

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        src = base / "store-v1"
        src.mkdir()
        originals = _fixture_store(src)
        source_digest = _store_digest(src)

        counts = store_counts(src)
        check(counts == {"records": 3, "transitions": 6, "by_version": {"1": 2, "2": 1}}, "fixture store counts")

        v1 = originals["a.json"]
        snapshot = copy.deepcopy(v1)
        up = migrate_record(v1, 2)
        check(v1 == snapshot, "migrate_record does not mutate its input")
        check(
            record_version(up) == 2 and up.get("migrated_from") == 1, "up stamps schema_version 2 and migrated_from 1"
        )
        check(migrate_record(up, 1) == snapshot, "down(up(v1)) == v1 exactly")
        check(migrate_record(migrate_record(up, 1), 2) == up, "up(down(v2)) == v2 exactly")

        try:
            migrate_record(v1, 99)
            check(False, "unknown target raises")
        except ValueError as exc:
            check("99" in str(exc), "unknown target raises ValueError naming the gap")

        up_store = base / "store-v2"
        receipt_up = migrate_store(src, up_store, 2, base / "receipt-up.json")
        check(receipt_up["reconciled"] is True, "up migration reconciles")
        check(receipt_up["records"] == 3, "up receipt record count")
        check(receipt_up["transitions_before"] == 6 and receipt_up["transitions_after"] == 6, "up receipt transitions")
        check(
            receipt_up["from_version"] == "mixed" and receipt_up["to_version"] == 2 and receipt_up["direction"] == "up",
            "up receipt header",
        )
        check(receipt_up["verbatim"] == ["notes.json"], "non-record file listed verbatim")
        check(
            (up_store / "notes.json").read_bytes() == (src / "notes.json").read_bytes(),
            "non-record file copied verbatim",
        )
        for rel in originals:
            migrated = json.loads((up_store / rel).read_text(encoding="utf-8"))
            check(record_version(migrated) == 2, f"migrated {rel} reads version 2")

        down_store = base / "store-v1-roundtrip"
        receipt_down = migrate_store(up_store, down_store, 1, base / "receipt-down.json")
        check(receipt_down["reconciled"] is True, "down migration reconciles")
        check(receipt_down["direction"] == "down" and receipt_down["from_version"] == 2, "down receipt header")
        for rel, original in originals.items():
            restored = json.loads((down_store / rel).read_text(encoding="utf-8"))
            # The two v1 originals were stamped by the up migration, so the
            # down migration must restore them exactly. The already-v2
            # original restores to its unstamped v1 form (the two keys the
            # down step removes).
            expected = (
                {k: v for k, v in original.items() if k not in ("schema_version", "migrated_from")}
                if "schema_version" in original
                else original
            )
            check(restored == expected, f"down migration restores {rel} exactly")

        check(_store_digest(src) == source_digest, "source store untouched")

        try:
            migrate_store(src, up_store, 2, base / "receipt-again.json")
            check(False, "existing destination refused")
        except ValueError:
            check(True, "existing destination refused")
        try:
            migrate_store(src, src / "inside", 2, base / "receipt-inside.json")
            check(False, "destination inside source refused")
        except ValueError:
            check(True, "destination inside source refused")

    if failures:
        print("SELF-TEST FAIL")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--version", type=Path, default=None, help="print the schema version of one record file")
    parser.add_argument("--counts", type=Path, default=None, help="print store_counts for a store as JSON")
    parser.add_argument("--migrate", action="store_true", help="migrate a store (needs --store/--to/--out/--receipt)")
    parser.add_argument("--store", type=Path, default=None, help="source store directory")
    parser.add_argument("--to", type=int, default=None, help="target schema version")
    parser.add_argument("--out", type=Path, default=None, help="destination store directory")
    parser.add_argument("--receipt", type=Path, default=None, help="receipt JSON path")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    try:
        if args.version is not None:
            record = _load_record(args.version)
            if record is None:
                print(f"{args.version}: not a JSON object run record")
                return 1
            print(record_version(record))
            return 0
        if args.counts is not None:
            print(json.dumps(store_counts(args.counts), indent=2))
            return 0
        if args.migrate:
            if args.store is None or args.to is None or args.out is None or args.receipt is None:
                parser.error("--migrate requires --store, --to, --out and --receipt")
            receipt = migrate_store(args.store, args.out, args.to, args.receipt)
            print(json.dumps(receipt, indent=2))
            return 0 if receipt["reconciled"] else 1
    except ValueError as exc:
        print(str(exc))
        return 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
