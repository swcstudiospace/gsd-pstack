#!/usr/bin/env python3
"""Append-only capture queue for notes, backlog items and seeds.

Store design
------------
Records live in one JSONL file (default .gsd/capture-queue/seeds.jsonl under
the repo root; override with --file). One JSON object per line:
{id, text, kind: note|backlog|seed, created_phase, dest,
status: open|promoted|built|dropped, promoted_ref?}.
--built PHASE records the phase in built_phase and --dropped WHY in
dropped_reason; those keys appear only on that outcome version.

The file is strictly append-only: lines are never deleted or rewritten.
A status flip (promote/close) appends a NEW VERSION of the record --
same id, updated status/outcome -- and readers fold the file by taking
the last line for each id. Trade-off: the file grows with history
(the audit trail) in exchange for never mutating a published line.

Ids are deterministic: S-0001, S-0002, ... from the largest numeric
suffix already in the file. No timestamps, no randomness, no network.
Unknown or already-closed ids on promote/close are refused with
exit 2 and the file is left byte-identical.

Commands print JSON to stdout (add/promote/close: the record; list:
a JSON array sorted by id); errors go to stderr.
Exit codes: 0 ok, 1 self-test failure, 2 usage/unknown-id.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - POSIX CI is the target
    fcntl = None  # type: ignore[assignment]

DEFAULT_REL = ".gsd/capture-queue/seeds.jsonl"
KINDS = ("note", "backlog", "seed")
STATUSES = ("open", "promoted", "built", "dropped")
_ID_RE = re.compile(r"^S-(\d+)$")
_ID_SUFFIX_RE = re.compile(r"^(.*?)(\d+)$")


def _fold_sort_key(record_id: str) -> tuple[str, int, str]:
    """Numeric-aware id key: split a trailing digit run so S-10000
    sorts after S-9999 (the ids are %04d minimum-width, not fixed)."""
    match = _ID_SUFFIX_RE.match(record_id)
    if match:
        return (match.group(1), int(match.group(2)), record_id)
    return (record_id, -1, record_id)


def resolve_store(repo: Path, file_arg: str | None) -> Path:
    """--file wins (relative to repo when not absolute); else default."""
    if file_arg:
        candidate = Path(file_arg)
        return candidate if candidate.is_absolute() else repo / candidate
    return repo / DEFAULT_REL


def load_raw(path: Path) -> list[dict[str, Any]]:
    """All lines in file order; missing file is an empty store."""
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for lineno, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ValueError(f"{path}:{lineno}: record must be an object with string id")
        records.append(record)
    return records


def fold(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Last version per id wins; result sorted by numeric id order."""
    latest: dict[str, dict[str, Any]] = {}
    for record in records:
        latest[record["id"]] = record
    return [latest[record_id] for record_id in sorted(latest, key=_fold_sort_key)]


def load_records(path: Path) -> list[dict[str, Any]]:
    return fold(load_raw(path))


def next_id(records: list[dict[str, Any]]) -> str:
    highest = 0
    for record in records:
        match = _ID_RE.match(record["id"])
        if match:
            highest = max(highest, int(match.group(1)))
    return f"S-{highest + 1:04d}"


@contextlib.contextmanager
def _store_lock(path: Path) -> Iterator[None]:
    """Exclusive flock on the store lock sidecar file.

    Serializes read-modify-append mutations across processes. Degrades
    to a no-op when fcntl is unavailable (POSIX CI is the target).
    """
    if fcntl is None:
        yield
        return
    lock_path = Path(str(path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def append_record(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def add_record(
    path: Path,
    text: str,
    kind: str = "seed",
    created_phase: str = "",
    dest: str = "",
) -> dict[str, Any]:
    """Append a new open record; return it. Empty text/kind refused."""
    if not text.strip():
        raise ValueError("text must not be empty")
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    with _store_lock(path):
        record = {
            "id": next_id(load_raw(path)),
            "text": text,
            "kind": kind,
            "created_phase": created_phase,
            "dest": dest,
            "status": "open",
        }
        append_record(path, record)
    return record


def transition(path: Path, record_id: str, status: str, field: str | None, value: str | None) -> dict[str, Any]:
    """Append a new version of an open record with a flipped status.

    Raises KeyError for an unknown id and ValueError when the record is
    already closed; in both cases nothing is appended.
    """
    with _store_lock(path):
        current = {r["id"]: r for r in load_records(path)}
        if record_id not in current:
            raise KeyError(record_id)
        record = dict(current[record_id])
        if record.get("status") != "open":
            raise ValueError(f"{record_id} already closed (status={record.get('status')})")
        record["status"] = status
        if field is not None:
            record[field] = value
        append_record(path, record)
    return record


def promote_record(path: Path, record_id: str, ref: str) -> dict[str, Any]:
    if not ref.strip():
        raise ValueError("promoted ref must not be empty")
    return transition(path, record_id, "promoted", "promoted_ref", ref)


def close_record(path: Path, record_id: str, outcome: str, value: str) -> dict[str, Any]:
    """outcome is promoted|built|dropped; value is REF/PHASE/WHY."""
    if not value.strip():
        raise ValueError("close value must not be empty")
    fields = {
        "promoted": "promoted_ref",
        "built": "built_phase",
        "dropped": "dropped_reason",
    }
    if outcome not in fields:
        raise ValueError(f"outcome must be one of {', '.join(sorted(fields))}")
    return transition(path, record_id, outcome, fields[outcome], value)


def list_records(path: Path, status: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
    records = load_records(path)
    if status is not None:
        records = [r for r in records if r.get("status") == status]
    if kind is not None:
        records = [r for r in records if r.get("kind") == kind]
    return records


def _emit(payload: object) -> None:
    print(json.dumps(payload, sort_keys=True))


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    script = Path(__file__).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "repo" / DEFAULT_REL

        def cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), "--file", str(store), *args],
                capture_output=True,
                text=True,
                check=False,
            )

        first = add_record(store, "alpha idea", kind="seed", created_phase="13", dest=".planning/seeds/")
        second = add_record(store, "beta note", kind="note")
        expect(
            (first["id"], second["id"], first["status"]) == ("S-0001", "S-0002", "open"),
            "add: sequential deterministic ids S-0001/S-0002 open",
        )

        listed = cli("list")
        expect(
            listed.returncode == 0
            and [r["id"] for r in json.loads(listed.stdout)] == ["S-0001", "S-0002"],
            "list: CLI returns both records sorted by id",
        )

        promoted = promote_record(store, "S-0001", "REQ-42")
        raw_lines = store.read_text(encoding="utf-8").splitlines()
        expect(
            promoted["status"] == "promoted" and promoted["promoted_ref"] == "REQ-42",
            "promote: status+promoted_ref set",
        )
        expect(
            len(raw_lines) == 3 and json.loads(raw_lines[0])["status"] == "open",
            "promote: append-new-version (3 lines, first line untouched)",
        )
        expect(
            [r["status"] for r in load_records(store)] == ["promoted", "open"],
            "promote: fold takes last version per id",
        )

        closed = cli("close", "S-0002", "--built", "14")
        expect(
            closed.returncode == 0 and json.loads(closed.stdout)["built_phase"] == "14"
            and json.loads(closed.stdout)["status"] == "built",
            "close: --built PHASE flips status with built_phase",
        )

        third = add_record(store, "gamma backlog", kind="backlog")
        dropped = close_record(store, third["id"], "dropped", "superseded")
        expect(
            dropped["status"] == "dropped" and dropped["dropped_reason"] == "superseded",
            "close: dropped records dropped_reason",
        )

        before = store.read_bytes()
        refused = cli("close", "S-9999", "--promoted", "REQ-1")
        expect(
            refused.returncode == 2 and store.read_bytes() == before,
            "close-unknown: exit 2 and file byte-identical",
        )
        refused_promote = cli("promote", "S-0001", "REQ-99")
        expect(
            refused_promote.returncode == 2 and store.read_bytes() == before,
            "promote-closed: exit 2 and file byte-identical",
        )

        expect(
            [r["id"] for r in list_records(store, status="promoted")] == ["S-0001"],
            "list: status filter sees promoted only",
        )

    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Append-only capture queue (notes/backlog/seeds).",
    )
    parser.add_argument("--repo", default=".", help="repository root (default: cwd)")
    parser.add_argument("--file", default=None, help="store path override")
    parser.add_argument("--json", action="store_true", help="accepted; output is always JSON")
    parser.add_argument("--self-test", action="store_true", help="run tempfile self-test")
    sub = parser.add_subparsers(dest="command")

    p_add = sub.add_parser("add", help="append a new record")
    p_add.add_argument("text", nargs="+", help="capture text")
    p_add.add_argument("--kind", choices=KINDS, default="seed")
    p_add.add_argument("--created-phase", default="")
    p_add.add_argument("--dest", default="")

    p_list = sub.add_parser("list", help="list folded records sorted by id")
    p_list.add_argument("--status", choices=STATUSES, default=None)
    p_list.add_argument("--kind", choices=KINDS, default=None)

    p_pro = sub.add_parser("promote", help="promote an open record")
    p_pro.add_argument("id")
    p_pro.add_argument("ref", nargs="?", default=None)
    p_pro.add_argument("--promoted", default=None, dest="promoted_ref")

    p_close = sub.add_parser("close", help="close an open record")
    p_close.add_argument("id")
    group = p_close.add_mutually_exclusive_group(required=True)
    group.add_argument("--promoted", default=None)
    group.add_argument("--built", default=None)
    group.add_argument("--dropped", default=None)

    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.command:
        parser.print_help(sys.stderr)
        return 2

    store = resolve_store(Path(args.repo).resolve(), args.file)
    try:
        if args.command == "add":
            _emit(add_record(store, " ".join(args.text), args.kind, args.created_phase, args.dest))
        elif args.command == "list":
            _emit(list_records(store, args.status, args.kind))
        elif args.command == "promote":
            ref = args.promoted_ref or args.ref
            if not ref:
                print("error: promote needs REF or --promoted REF", file=sys.stderr)
                return 2
            _emit(promote_record(store, args.id, ref))
        elif args.command == "close":
            if args.promoted is not None:
                outcome, value = "promoted", args.promoted
            elif args.built is not None:
                outcome, value = "built", args.built
            else:
                outcome, value = "dropped", args.dropped
            _emit(close_record(store, args.id, outcome, value))
        else:  # pragma: no cover - argparse restricts choices
            return 2
    except KeyError:
        print(f"error: unknown id {getattr(args, 'id', '')}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
