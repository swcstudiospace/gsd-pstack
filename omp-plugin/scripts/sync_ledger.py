#!/usr/bin/env python3
"""Idempotent tracker-sync ledger (projection-first, no network code).

Rules:

- No transport module is imported and no network call exists here.  The
  tracker is reached only through an *injected* client object exposing
  ``lookup(key) -> remote_id | None``, ``create(key, payload) -> remote_id``
  and ``update(remote_id, payload)``.  There is no delete/close operation.
- A sync key is ``<milestone>:<phase>:<step>``; every part must match
  ``^[a-z0-9][a-z0-9_-]{0,40}$``.
- State lives only under ``<root>/.gsd/_sync/`` (Core-owned): ``ledger.jsonl``
  (append-only; one JSON record per line, appended atomically under flock)
  and ``gaps.jsonl`` (degradation notes).  Record kinds: ``intent``
  {key, op create|update, payload_hash, seq}, ``confirm`` {key, remote_id,
  seq}, ``abandon`` {key, reason, seq}.
- Payloads are hashed (sha256 of canonical JSON).  Only the hash and ids
  are persisted; external text is data and never written to any file.
- ``plan_sync`` is pure.  An intent with no confirm becomes ``reconcile``:
  the client's ``lookup(key)`` runs before any create, so a crash between
  intent and confirm never duplicates a remote item.
- ``apply_sync`` is dry-run by default (zero client calls, zero writes).
  A real apply additionally requires ``<root>/.planning/run-ledger/
  sync-map.json`` (read-only here) to be a valid map carrying a non-null
  ``h4_resume`` live-read confirmation; otherwise it is refused with reason
  ``projection_only``.  RateLimited is retried with bounded exponential
  backoff through an injected ``sleep``; AuthError degrades (gap line,
  remaining remote work skipped, exit 3).

CLI: ``sync_ledger.py --root R status|plan --items FILE|apply --items FILE
[--confirm-live [--client FILE.py]]|--self-test``.  ``--client`` names a
parent-authored Python file defining ``make_client()``; it is loaded only
after the live gate passes.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    Callable,
    Literal,
    Protocol,
    TypeVar,
    cast,
    overload,
)

if TYPE_CHECKING:
    from types import ModuleType

T = TypeVar("T")

KEY_PART_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
REMOTE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
REASON_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
OPS = ("create", "update")
KINDS = ("intent", "confirm", "abandon")
STATE_DIR = (".gsd", "_sync")
SYNC_MAP_REL = (".planning", "run-ledger", "sync-map.json")
MAX_ITEMS_BYTES = 4 * 1024 * 1024
MAX_TRIES = 4
BACKOFF_BASE = 0.5
BACKOFF_CAP = 8.0


class SyncError(Exception):
    """Usage / validation / integrity failure (CLI exit 2)."""


class RateLimited(Exception):
    """Raised by a client when the tracker asks to slow down."""


class AuthError(Exception):
    """Raised by a client when credentials are missing or rejected."""


class RetriesExhausted(Exception):
    """RateLimited persisted through every allowed try."""


class SyncClient(Protocol):
    """The injected tracker client."""

    def lookup(self, key: str) -> str | None: ...

    def create(self, key: str, payload: dict[str, Any]) -> str: ...

    def update(self, remote_id: str, payload: dict[str, Any]) -> object: ...


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def validate_key(key: object) -> str:
    """Return key if it is ``<milestone>:<phase>:<step>`` else raise."""
    if not isinstance(key, str) or "\x00" in key:
        raise SyncError("invalid_key")
    parts = key.split(":")
    if len(parts) != 3 or not all(KEY_PART_RE.match(p) for p in parts):
        raise SyncError("invalid_key")
    return key


def canonical_json(value: object) -> str:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError) as exc:
        raise SyncError("payload_not_json") from exc


def payload_hash(payload: object) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def normalize_items(raw: object) -> list[dict[str, Any]]:
    """Validate a desired-items document; return [{key, payload}] (ordered)."""
    if isinstance(raw, dict):
        raw = raw.get("items")
    if not isinstance(raw, list):
        raise SyncError("items_not_a_list")
    items: list[dict[str, Any]]
    seen: set[str]
    items, seen = [], set()
    for entry in raw:
        if not isinstance(entry, dict) or set(entry) != {"key", "payload"}:
            raise SyncError("malformed_item")
        key = validate_key(entry["key"])
        if not isinstance(entry["payload"], dict):
            raise SyncError("malformed_item")
        canonical_json(entry["payload"])
        if key in seen:
            raise SyncError("duplicate_key")
        seen.add(key)
        items.append({"key": key, "payload": entry["payload"]})
    return items


def _validate_record(rec: object) -> dict[str, Any]:
    if not isinstance(rec, dict):
        raise SyncError("ledger_corrupt")
    kind = rec.get("kind")
    seq = rec.get("seq")
    if kind not in KINDS or not isinstance(seq, int) or isinstance(seq, bool):
        raise SyncError("ledger_corrupt")
    validate_key(rec.get("key"))
    if kind == "intent":
        ok = rec.get("op") in OPS and HASH_RE.match(str(rec.get("payload_hash")))
    elif kind == "confirm":
        remote_id = rec.get("remote_id")
        ok = isinstance(remote_id, str) and REMOTE_ID_RE.match(remote_id)
    else:
        ok = REASON_RE.match(str(rec.get("reason")))
    if not ok:
        raise SyncError("ledger_corrupt")
    return rec


def ledger_state(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Fold ledger records into {key: state}.

    state = {remote_id, confirmed_hash, pending{op,payload_hash,seq}|None,
    touched}.  ``touched`` means an intent was ever written for the key.
    """
    state: dict[str, dict[str, Any]] = {}
    for rec in records:
        st = state.setdefault(
            rec["key"],
            {"remote_id": None, "confirmed_hash": None, "pending": None,
             "touched": False},
        )
        if rec["kind"] == "intent":
            st["pending"] = {"op": rec["op"], "payload_hash": rec["payload_hash"],
                             "seq": rec["seq"]}
            st["touched"] = True
        elif rec["kind"] == "confirm":
            if st["pending"] is not None:
                st["confirmed_hash"] = st["pending"]["payload_hash"]
            st["remote_id"] = rec["remote_id"]
            st["pending"] = None
        else:
            st["pending"] = None
    return state


def _plan_one(
    item: dict[str, Any], st: dict[str, Any] | None
) -> dict[str, Any]:
    key = item["key"]
    new_hash = payload_hash(item["payload"])
    action: dict[str, Any] = {"key": key, "payload_hash": new_hash, "payload": item["payload"],
              "remote_id": None, "op": None}
    if st is None or not st["touched"]:
        action.update(action="create", op="create")
    elif st["pending"] is not None or st["remote_id"] is None:
        action.update(action="reconcile",
                      op=(st["pending"] or {"op": "create"})["op"],
                      remote_id=st["remote_id"],
                      pending_hash=(st["pending"] or {}).get("payload_hash"))
    elif st["confirmed_hash"] == new_hash:
        action.update(action="noop", remote_id=st["remote_id"])
    else:
        action.update(action="update", op="update", remote_id=st["remote_id"])
    return action


def plan_sync(
    desired_items: list[dict[str, Any]], ledger: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Pure plan: one action per desired item, in input order.

    ``ledger`` is the list of ledger records.  Actions: create, update,
    noop, reconcile (intent without confirm: lookup before any create).
    """
    state = ledger_state(ledger)
    return [_plan_one(item, state.get(item["key"])) for item in desired_items]


def public_action(action: dict[str, Any]) -> dict[str, Any]:
    """Action without the payload (safe to print)."""
    return {k: v for k, v in action.items() if k != "payload"}


# ---------------------------------------------------------------------------
# State files (I/O)
# ---------------------------------------------------------------------------

def _resolve_root(root: str | Path) -> Path:
    root = Path(root)
    if "\x00" in str(root) or not root.is_dir():
        raise SyncError("root_not_a_directory")
    return root.resolve()


@overload
def _state_dir(root: str | Path, create: Literal[True]) -> Path: ...


@overload
def _state_dir(root: str | Path, create: bool) -> Path | None: ...


def _state_dir(root: str | Path, create: bool) -> Path | None:
    """Return <root>/.gsd/_sync, refusing symlinks and escapes."""
    root = _resolve_root(root)
    path = root
    for part in STATE_DIR:
        path = path / part
        if path.is_symlink():
            raise SyncError("state_path_symlink")
        if not path.exists():
            if not create:
                return None
            path.mkdir(mode=0o700)
    resolved = path.resolve()
    if root not in resolved.parents:
        raise SyncError("state_path_escape")
    return resolved


def read_ledger(root: str | Path) -> list[dict[str, Any]]:
    """Return validated ledger records (empty if no ledger yet)."""
    sdir = _state_dir(root, create=False)
    if sdir is None:
        return []
    path = sdir / "ledger.jsonl"
    if path.is_symlink():
        raise SyncError("state_path_symlink")
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SyncError("ledger_unreadable") from exc
    if data and not data.endswith(b"\n"):
        raise SyncError("ledger_corrupt")
    for line in data.splitlines():
        try:
            rec = json.loads(line)
        except ValueError as exc:
            raise SyncError("ledger_corrupt") from exc
        records.append(_validate_record(rec))
    return records


def _open_locked(path: Path, flags: int = 0) -> int:
    return os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | flags,
                 0o600)


def _append(
    root: str | Path, filename: str, record: dict[str, Any], assign_seq: bool
) -> dict[str, Any]:
    """Append one JSON line atomically under flock (single O_APPEND write)."""
    sdir = _state_dir(root, create=True)
    fd = _open_locked(sdir / filename)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if assign_seq:
            os.lseek(fd, 0, os.SEEK_SET)
            chunks = []
            while True:
                buf = os.read(fd, 1 << 20)
                if not buf:
                    break
                chunks.append(buf)
            seq = 0
            for line in b"".join(chunks).splitlines():
                try:
                    seq = max(seq, int(json.loads(line).get("seq", 0)))
                except (ValueError, AttributeError, TypeError) as exc:
                    raise SyncError("ledger_corrupt") from exc
            record = dict(record, seq=seq + 1)
        line = (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
        view = memoryview(line)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
        return record
    finally:
        os.close(fd)  # closing releases the flock


def append_intent(
    root: str | Path, key: str, op: str, phash: str
) -> dict[str, Any]:
    if op not in OPS or not HASH_RE.match(phash):
        raise SyncError("invalid_intent")
    return _append(root, "ledger.jsonl",
                   {"kind": "intent", "key": validate_key(key), "op": op,
                    "payload_hash": phash}, True)


def append_confirm(
    root: str | Path, key: str, remote_id: object
) -> dict[str, Any]:
    if not isinstance(remote_id, str) or not REMOTE_ID_RE.match(remote_id):
        raise SyncError("invalid_remote_id")
    return _append(root, "ledger.jsonl",
                   {"kind": "confirm", "key": validate_key(key),
                    "remote_id": remote_id}, True)


def abandon(root: str | Path, key: str, reason: str) -> dict[str, Any]:
    """Withdraw a pending intent (library only; never deletes remote data)."""
    if not isinstance(reason, str) or not REASON_RE.match(reason):
        raise SyncError("invalid_reason")
    return _append(root, "ledger.jsonl",
                   {"kind": "abandon", "key": validate_key(key),
                    "reason": reason}, True)


def append_gap(root: str | Path, key: str, reason: str) -> dict[str, Any]:
    return _append(root, "gaps.jsonl",
                   {"kind": "gap", "key": validate_key(key),
                    "reason": reason}, False)


class _ApplyLock:
    """Non-blocking exclusive lock so two applies cannot interleave."""

    def __init__(self, root: str | Path) -> None:
        self.root = root
        self.fd: int | None = None

    def __enter__(self) -> _ApplyLock:
        sdir = _state_dir(self.root, create=True)
        try:
            self.fd = _open_locked(sdir / "apply.lock")
        except OSError as exc:
            raise SyncError("apply_lock_unopenable") from exc
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(self.fd)
            self.fd = None
            raise SyncError("apply_locked") from exc
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        if self.fd is not None:
            os.close(self.fd)
        return False


# ---------------------------------------------------------------------------
# Live gate (read-only on sync-map.json)
# ---------------------------------------------------------------------------

def _load_gate_module() -> ModuleType:
    path = Path(__file__).resolve().with_name("integration_gate.py")
    spec = importlib.util.spec_from_file_location("_sync_ledger_gate", path)
    if spec is None or spec.loader is None:  # pragma: no cover - import machinery
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("_sync_ledger_gate", module)
    spec.loader.exec_module(module)
    return module


def live_gate(root: str | Path) -> tuple[bool, str]:
    """Return (ok, detail).  ok only for a valid sync-map with h4_resume set."""
    path = _resolve_root(root).joinpath(*SYNC_MAP_REL)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False, "sync_map_missing"
    except (OSError, ValueError):
        return False, "sync_map_unreadable"
    try:
        errors = _load_gate_module().validate_sync_map(doc)
    except Exception:  # gate module unavailable: fail closed
        return False, "gate_unavailable"
    if errors:
        return False, "sync_map_invalid"
    if doc.get("h4_resume") is None:
        return False, "h4_resume_null"
    return True, "live_read_confirmed"


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def _call(
    fn: Callable[..., T], args: tuple[object, ...],
    sleep: Callable[[float], object], max_tries: int,
) -> T | None:
    """Call fn(*args); retry RateLimited with bounded exponential backoff."""
    for attempt in range(max_tries):
        try:
            return fn(*args)
        except RateLimited as exc:
            if attempt == max_tries - 1:
                raise RetriesExhausted() from exc
            sleep(min(BACKOFF_BASE * (2 ** attempt), BACKOFF_CAP))
    return None


def _execute(
    root: str | Path, action: dict[str, Any], client: SyncClient,
    sleep: Callable[[float], object], max_tries: int,
) -> str:
    """Run one action; return the result status string."""
    kind, key, phash = action["action"], action["key"], action["payload_hash"]
    payload = action["payload"]
    if kind == "noop":
        return "noop"
    if kind == "reconcile":
        found = _call(client.lookup, (key,), sleep, max_tries)
        remote_id = found or action.get("remote_id")
        if remote_id and action["op"] == "create" and found \
                and action.get("pending_hash") == phash \
                and action.get("remote_id") is None:
            append_confirm(root, key, found)  # create landed; payload equal
            return "reconciled"
        if remote_id:
            append_intent(root, key, "update", phash)
            _call(client.update, (remote_id, payload), sleep, max_tries)
            append_confirm(root, key, remote_id)
            return "reconciled_updated"
        kind = "create"  # lookup proved absence
    if kind == "create":
        append_intent(root, key, "create", phash)
        remote_id = _call(client.create, (key, payload), sleep, max_tries)
        append_confirm(root, key, remote_id)
        return "created"
    append_intent(root, key, "update", phash)
    _call(client.update, (action["remote_id"], payload), sleep, max_tries)
    append_confirm(root, key, action["remote_id"])
    return "updated"


def apply_sync(
    actions: list[dict[str, Any]], client: SyncClient | None, *,
    root: str | Path, dry_run: bool = True,
    sleep: Callable[[float], object] = time.sleep, max_tries: int = MAX_TRIES,
) -> dict[str, Any]:
    """Apply a plan.  Dry-run by default: no client calls, no writes.

    Returns {mode, status, exit_code, reason, results}.  status: ok |
    refused | degraded | failed.
    """
    results: list[dict[str, Any]]
    results = [{"key": a["key"], "action": a["action"], "status": "planned"}
               for a in actions]
    if dry_run:
        return {"mode": "dry-run", "status": "ok", "exit_code": 0,
                "reason": None, "results": results}
    ok, detail = live_gate(root)
    if not ok:
        return {"mode": "refused", "status": "refused", "exit_code": 1,
                "reason": "projection_only", "detail": detail,
                "results": results}
    outcome: dict[str, Any]
    outcome = {"mode": "live", "status": "ok", "exit_code": 0, "reason": None,
               "results": results}
    try:
        with _ApplyLock(root):
            _run_live(root, actions, cast("SyncClient", client), sleep,
                      max_tries, results, outcome)
    except SyncError as exc:  # lock held elsewhere or ledger unreadable
        outcome.update(mode="refused", status="refused", exit_code=1,
                       reason=str(exc))
    return outcome


def _run_live(
    root: str | Path, actions: list[dict[str, Any]], client: SyncClient,
    sleep: Callable[[float], object], max_tries: int,
    results: list[dict[str, Any]], outcome: dict[str, Any],
) -> None:
    # Re-plan under the lock so a stale plan cannot duplicate work.
    fresh = plan_sync(
        [{"key": a["key"], "payload": a["payload"]} for a in actions],
        read_ledger(root))
    halted: str | None = None
    for idx, action in enumerate(fresh):
        row = results[idx]
        row["action"] = action["action"]
        if halted is not None:
            row["status"] = "skipped"
            if halted == "auth_error" and action["action"] != "noop":
                append_gap(root, action["key"], "auth_error")
            continue
        try:
            row["status"] = _execute(root, action, client, sleep, max_tries)
        except RetriesExhausted:
            row["status"] = "retries_exhausted"
            halted = "retries_exhausted"
            outcome.update(status="failed", exit_code=1, reason=halted)
        except AuthError:
            row["status"] = "auth_error"
            halted = "auth_error"
            append_gap(root, action["key"], "auth_error")
            outcome.update(status="degraded", exit_code=3, reason=halted)
        except SyncError as exc:
            row["status"] = "failed"
            halted = str(exc)
            outcome.update(status="failed", exit_code=1, reason=halted)
        except Exception as exc:  # message may carry secrets: type only
            row["status"] = "client_error"
            halted = "client_error"
            outcome.update(status="failed", exit_code=1,
                           reason=f"client_error:{type(exc).__name__}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _emit(obj: object) -> None:
    print(json.dumps(obj, sort_keys=True))


def _usage_error(message: str) -> int:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)
    return 2


def _load_items(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.is_file():
        raise SyncError("items_file_missing")
    if p.stat().st_size > MAX_ITEMS_BYTES:
        raise SyncError("items_file_too_large")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SyncError("items_file_invalid") from exc
    return normalize_items(raw)


def _load_client(path: str | Path) -> SyncClient:
    p = Path(path)
    if not p.is_file():
        raise SyncError("client_file_missing")
    spec = importlib.util.spec_from_file_location("_sync_ledger_client", p)
    if spec is None or spec.loader is None:
        raise SyncError("client_file_invalid")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    factory = getattr(module, "make_client", None)
    if not callable(factory):
        raise SyncError("client_factory_missing")
    return cast("SyncClient", factory())


def status_report(
    root: str | Path, items: list[dict[str, Any]] | None = None
) -> tuple[dict[str, Any], bool]:
    records = read_ledger(root)
    state = ledger_state(records)
    pending = sorted(k for k, s in state.items() if s["pending"] is not None)
    confirmed = sorted(k for k, s in state.items()
                       if s["remote_id"] is not None and s["pending"] is None)
    report: dict[str, Any]
    report = {"records": len(records), "confirmed": confirmed,
              "pending_intents": pending, "actions": None}
    needs = bool(pending)
    if items is not None:
        actions = plan_sync(items, records)
        report["actions"] = [public_action(a) for a in actions
                             if a["action"] != "noop"]
        needs = needs or bool(report["actions"])
    return report, needs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sync_ledger.py", allow_abbrev=False,
        description="Idempotent tracker-sync ledger (projection-first; no "
                    "network code).",
        epilog="Exit codes: 0 ok/noop, 1 refused or action pending in status "
               "(also retries exhausted), 2 usage/IO error, 3 degraded "
               "(auth error or no client available).")
    parser.add_argument("--root", help="repo root")
    parser.add_argument("--self-test", action="store_true",
                        help="run built-in fixtures (exit 0 pass / 1 fail)")
    sub = parser.add_subparsers(dest="command")
    sp = sub.add_parser("status", allow_abbrev=False)
    sp.add_argument("--items")
    sp = sub.add_parser("plan", allow_abbrev=False)
    sp.add_argument("--items", required=True)
    sp = sub.add_parser("apply", allow_abbrev=False)
    sp.add_argument("--items", required=True)
    sp.add_argument("--confirm-live", action="store_true",
                    help="real apply (default is dry-run)")
    sp.add_argument("--client", help="FILE.py defining make_client()")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code not in (0, None) else 0
    if args.self_test:
        return _self_test()
    if not args.command or not args.root:
        return _usage_error("--root and a subcommand are required")
    try:
        root = _resolve_root(args.root)
        items = _load_items(args.items) if args.items else None
        if args.command == "status":
            report, needs = status_report(root, items)
            _emit(report)
            return 1 if needs else 0
        actions = plan_sync(
            cast("list[dict[str, Any]]", items), read_ledger(root))
        if args.command == "plan":
            _emit({"actions": [public_action(a) for a in actions]})
            return 0
        if not args.confirm_live:
            res = apply_sync(actions, None, root=root, dry_run=True)
            res["actions"] = [public_action(a) for a in actions]
            _emit(res)
            return cast("int", res["exit_code"])
        ok, detail = live_gate(root)
        if not ok:
            res = apply_sync(actions, None, root=root, dry_run=False)
            _emit(res)
            return cast("int", res["exit_code"])
        if not args.client:
            _emit({"mode": "live", "status": "degraded", "exit_code": 3,
                   "reason": "client_unavailable"})
            return 3
        client = _load_client(args.client)
        res = apply_sync(actions, client, root=root, dry_run=False)
        _emit(res)
        return cast("int", res["exit_code"])
    except SyncError as exc:
        return _usage_error(str(exc))


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

class _FakeClient:
    def __init__(self) -> None:
        self.remote: dict[str, tuple[str, dict[str, Any]]] = {}
        self.calls: list[str] = []

    def lookup(self, key: str) -> str | None:
        self.calls.append("lookup")
        for rid, (k, _p) in self.remote.items():
            if k == key:
                return rid
        return None

    def create(self, key: str, payload: dict[str, Any]) -> str:
        self.calls.append("create")
        rid = f"R{len(self.remote) + 1}"
        self.remote[rid] = (key, payload)
        return rid

    def update(self, remote_id: str, payload: dict[str, Any]) -> None:
        self.calls.append("update")
        self.remote[remote_id] = (self.remote[remote_id][0], payload)


def _self_test() -> int:
    failures: list[str] = []

    def check(name: str, cond: object) -> None:
        if not cond:
            failures.append(name)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".planning" / "run-ledger").mkdir(parents=True)
        items: list[dict[str, Any]]
        items = [{"key": "m1:p2:s3", "payload": {"title": "t"}}]
        client = _FakeClient()
        acts = plan_sync(items, read_ledger(root))
        check("plan-create", acts[0]["action"] == "create")
        res = apply_sync(acts, client, root=root)
        check("dry-run-silent", res["exit_code"] == 0 and not client.calls
              and read_ledger(root) == [])
        res = apply_sync(acts, client, root=root, dry_run=False)
        check("projection-only", res["exit_code"] == 1
              and res["reason"] == "projection_only" and not client.calls)
        smap = {"schema_version": 1,
                "h4_resume": {"recorded_by": "p", "recorded_at": "t", "note": "n"},
                "graph_id": None,
                "notion": {"data_source": None,
                           "fields": {"title": None, "status": None, "pr": None}},
                "linear_status_map": {"not-started": None, "in-progress": None,
                                      "done": None, "blocked": None},
                "entities": []}
        (root / ".planning" / "run-ledger" / "sync-map.json").write_text(
            json.dumps(smap), encoding="utf-8")
        res = apply_sync(acts, client, root=root, dry_run=False)
        check("live-create", res["exit_code"] == 0 and len(client.remote) == 1)
        acts = plan_sync(items, read_ledger(root))
        check("noop", acts[0]["action"] == "noop")
        apply_sync(acts, client, root=root, dry_run=False)
        check("idempotent", len(client.remote) == 1)
        items[0]["payload"]["title"] = "t2"
        acts = plan_sync(items, read_ledger(root))
        check("update", acts[0]["action"] == "update")
        apply_sync(acts, client, root=root, dry_run=False)
        check("updated", client.remote["R1"][1]["title"] == "t2")
        try:
            validate_key("Bad:key")
            check("bad-key", False)
        except SyncError:
            pass
    print("sync_ledger self-test: " + ("FAIL " + ", ".join(failures)
                                       if failures else "PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
