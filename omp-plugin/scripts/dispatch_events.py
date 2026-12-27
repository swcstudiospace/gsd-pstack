#!/usr/bin/env python3
"""Versioned, failure-isolated event log for /gsd-poteto fan-out dispatch.

The fan-out chain (dispatch -> unit -> subcommand -> workbook -> join) emits
one small JSON event per state change so an operator can watch which
subagent (unit) was bound to which subcommand and workbooks and what state
it is in. Transport is a local append-only JSONL file, one per run:

    .gsd/_events/<run_id>.jsonl

Emission is best-effort: ``emit`` never raises and never changes a caller's
result; any failure (bad input, unwritable log, symlinked path, oversize
event) returns ``False`` and writes nothing. Readers are pure over the
bytes: a reducer folds the events into a model that every renderer consumes.

Data shape
----------
envelope v1 (one JSON object per line, every key always present)::

    {"schema_version": 1, "event_id": "<run_id>:<seq>", "run_id": str,
     "seq": int >= 1, "type": "run.started" | "unit.bound" | "unit.parked"
        | "unit.started" | "unit.succeeded" | "unit.failed" | "run.finished",
     "ts": "YYYY-MM-DDTHH:MM:SSZ"   (display only, never used for ordering),
     "unit_id": str | null, "subcommand": str | null,
     "workbook": str | null  (repo-relative, <= 200 chars),
     "workbooks": [str] | null  (ordered, 1..MAX_WORKBOOKS entries, each
                                 validated like ``workbook``),
     "steps": [{"workbook": str, "ok": bool}]  (OPTIONAL: present only when
                                 non-null; per-workbook verification results in
                                 workbook order, 1..MAX_WORKBOOKS),
     "record_id": str | null, "duration_ms": int | null,
     "error": {"code": str, "summary": str} | null,
     "detail": {"units": int} | {"succeeded", "failed", "parked",
                                  "pending": int} | null}

A unit bound to K > 1 workbooks emits ``workbooks`` (and ``workbook`` null);
an unsafe entry anywhere in the list drops the whole event. Logs written
before multi-workbook units carry only ``workbook``. ``steps`` is optional:
events without it (every K == 1 event, old logs) keep the exact 14-key
envelope; an invalid steps list drops the event on emit and degrades to
absent on read.

The envelope is built from named parameters only (allowlist): unknown fields
are dropped. ``error.summary`` is control-character neutralised,
secret-scrubbed, made repo-relative and clipped to 200 characters before it
is written.

``seq`` is assigned by the emitter as (last seq in the log) + 1 while
holding an exclusive ``flock`` on the same descriptor used for the single
``os.write`` append, so concurrent processes get unique contiguous numbers.
Ordering is by ``seq``; the wall clock is display only.

reducer model::

    {"schema_version": 1, "run_id": str,
     "state": "empty" | "live" | "complete" | "partial" | "error",
     "problems": [str], "unsupported_version": bool,
     "gaps": [[from_seq, to_seq]], "events_seen": int, "duplicates": int,
     "invalid_lines": int, "last_seq": int, "started": bool,
     "finished": bool,
     "counts": {"pending", "running", "succeeded", "failed", "parked": int},
     "units": [{"unit_id", "status", "subcommand", "workbook", "workbooks",
                "steps", "record_id", "error": {"code", "summary"} | null,
                "started_at", "ended_at", "duration_ms", "last_seq",
                "orphan"}]}   # sorted by unit_id

``workbooks`` is always a list in the reduced unit: the bound list, or the
singular ``workbook`` as a one-item list for older logs, or empty.
``steps`` is the latest non-null per-workbook steps list seen for the unit,
or null.
``events_seen`` is the number of distinct accepted events; ``duplicates``
the number of extra copies dropped. Every other field is identical for any
permutation and any duplication of the same event set.

Usage
-----
    dispatch_events.py [--repo ROOT] show RUN_ID|latest
    dispatch_events.py [--repo ROOT] emit RUN_ID TYPE [--unit-id ID]
        [--subcommand NAME] [--workbook PATH] [--record-id ID]
        [--duration-ms N] [--error-code CODE] [--error-summary TEXT]
    dispatch_events.py --self-test

Exit codes: ``show`` 0 empty/live/complete, 1 partial/error, 2 usage;
``emit`` 0 written, 1 not written, 2 usage; --self-test 0 pass / 1 fail.
Errors go to stderr as JSON, never a traceback.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import random
import re
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, NoReturn, TypeGuard, cast

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import core_contract  # noqa: E402

try:  # best effort where fcntl is missing (non-POSIX)
    import fcntl
except ImportError:  # pragma: no cover - platform dependent
    fcntl = None  # type: ignore[assignment]

SCHEMA_VERSION = 1
EVENT_TYPES = (
    "run.started",
    "unit.bound",
    "unit.parked",
    "unit.started",
    "unit.succeeded",
    "unit.failed",
    "run.finished",
)
UNIT_STATUS = {
    "unit.bound": "pending",
    "unit.started": "running",
    "unit.succeeded": "succeeded",
    "unit.failed": "failed",
    "unit.parked": "parked",
}
STATES = ("empty", "live", "complete", "partial", "error")

MAX_LINE_BYTES = 16384
MAX_LOG_BYTES = 4 * 1024 * 1024
TAIL_BYTES = 64 * 1024
LOCK_TIMEOUT_S = 5.0
MAX_PROBLEMS = 20
SUMMARY_MAX = 200
WORKBOOK_MAX = 200
MAX_WORKBOOKS = 20
_MAX_SEQ = 2**53
_MAX_COUNT = 10**9
_PRESCRUB_CAP = 20000

_RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}")
_UNIT_ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,40}")
_CODE_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,40}")
_RECORD_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,120}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_DRIVE_RE = re.compile(r"[A-Za-z]:[\\/]")
# The shared token shapes, then this log's stricter context rules.
# The shared bearer rule is left out: it can match only the head of a token,
# removing the word the stricter local rule needs to catch the rest.
_SECRETS = tuple(pattern for kind, pattern in core_contract.SECRET_PATTERNS if kind != "bearer_token") + tuple(
    re.compile(pattern)
    for pattern in (
        # Deliberate over-redaction, do not "dedupe" against the shared table:
        # its prefix rules need a left word boundary, but error summaries are
        # free text where a key can be glued to preceding characters (and then
        # straddle the clip). This log fails closed. JWT and private-key shapes
        # need no local copy: the shared rules have no boundary.
        r"sk-[A-Za-z0-9_-]{16,}",
        r"gh[pousr]_[A-Za-z0-9]{20,}",
        r"github_pat_[A-Za-z0-9_]{20,}",
        r"xox[abprs]-[A-Za-z0-9-]{10,}",
        r"AKIA[0-9A-Z]{16}",
        # A quoted value may hold spaces; an unterminated quote runs to the end
        # (over-redacting prose such as an apostrophe is intended).
        r"(?i)bearer\s+(?:\"[^\"]*\"?|'[^']*'?|\S+)",
        r"(?i)authorization[A-Za-z0-9_-]*[\"']?\s*[=:]\s*"
        r"(?:\"[^\"]*\"|'[^']*'|(?:[A-Za-z][A-Za-z0-9_-]*\s+)?\S+)",
        r"(?i)(?:token|secret|password|passwd|api[_-]?key|authorization)"
        r"[A-Za-z0-9_-]*[\"']?\s*[=:]\s*(?:\"[^\"]*\"|'[^']*'|\S+)",
        # URL userinfo: scheme://user:password@host keeps scheme and host; a
        # bare scheme://TOKEN@host is redacted only for long token-like userinfo
        # so ordinary usernames (ssh://git@host) survive.
        r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)",
        r"(?<=://)[A-Za-z0-9_-]{20,}(?=@)",
    )
)
_REDACTED = "[REDACTED]"
_DETAIL_KEYS_UNITS = frozenset({"units"})
_DETAIL_KEYS_JOIN = frozenset({"succeeded", "failed", "parked", "pending"})
_FLAG_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_FLAG_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_FLAG_NONBLOCK = getattr(os, "O_NONBLOCK", 0)


class _Refused(Exception):
    """A path component is a symlink or of the wrong kind."""


# --------------------------------------------------------------------------
# Validation and sanitising helpers
# --------------------------------------------------------------------------


def _is_run_id(value: object) -> bool:
    return isinstance(value, str) and _RUN_ID_RE.fullmatch(value) is not None


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _neutralise(text: str) -> str:
    text = _CONTROL.sub("?", text)
    if text.isascii():
        return text
    return "".join("?" if unicodedata.category(ch) == "Cf" else ch for ch in text)


def _scrub(text: str) -> str:
    for pattern in _SECRETS:
        text = pattern.sub(_REDACTED, text)
    return text


def _clean_text(text: str, limit: int) -> str:
    """Neutralise control characters, scrub secrets, clip to ``limit``."""
    text = _scrub(_neutralise(text[:_PRESCRUB_CAP]))
    return text[:limit]


def _repo_variants(repo: str | os.PathLike[str]) -> list[str]:
    variants: set[str] = set()
    base = Path(repo)
    for candidate in (base.absolute(), base.resolve()):
        text = str(candidate).rstrip("/\\")
        if len(text) > 1:
            variants.add(text)
    return sorted(variants, key=len, reverse=True)


def _relativise(text: str, repo: str | os.PathLike[str]) -> str:
    for variant in _repo_variants(repo):
        for sep in ("/", "\\"):
            text = text.replace(variant + sep, "")
        text = text.replace(variant, ".")
    return text


def _valid_workbooks(value: object) -> list[str] | None:
    """The valid workbook list, or None unless every entry is safe."""
    if not isinstance(value, list) or not value or len(value) > MAX_WORKBOOKS:
        return None
    items = [_valid_workbook(w) for w in value]
    return None if None in items else cast("list[str]", items)


def _valid_steps(value: object) -> list[dict[str, Any]] | None:
    """The valid per-workbook steps list, or None unless every entry is safe."""
    if not isinstance(value, list) or not value or len(value) > MAX_WORKBOOKS:
        return None
    items = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"workbook", "ok"}:
            return None
        workbook = _valid_workbook(item.get("workbook"))
        ok = item.get("ok")
        if workbook is None or not isinstance(ok, bool):
            return None
        items.append({"workbook": workbook, "ok": ok})
    return items


def _valid_workbook(value: object) -> str | None:
    """The workbook string, or None when it is not a safe repo-relative path."""
    if not isinstance(value, str) or not value or len(value) > WORKBOOK_MAX:
        return None
    if "\0" in value or value.startswith(("/", "\\")):
        return None
    if _DRIVE_RE.match(value):
        return None
    if ".." in re.split(r"[\\/]", value):
        return None
    return _neutralise(value)


def _valid_detail(value: object) -> dict[str, int] | Literal[False] | None:
    """The detail dict (copied), None, or the sentinel False when invalid."""
    if value is None:
        return None
    if not isinstance(value, dict):
        return False
    keys = frozenset(value)
    if keys not in (_DETAIL_KEYS_UNITS, _DETAIL_KEYS_JOIN):
        return False
    out = {}
    for key in sorted(keys):
        item = value[key]
        if not _is_int(item) or not 0 <= item <= _MAX_COUNT:
            return False
        out[key] = item
    return out


def _build_error(fields: dict[str, Any], repo: str | os.PathLike[str]) -> tuple[bool, dict[str, str] | None]:
    """(ok, error-or-None). Accepts ``error={...}`` or error_code/summary."""
    raw = fields.get("error")
    if raw is None and ("error_code" in fields or "error_summary" in fields):
        raw = {"code": fields.get("error_code"), "summary": fields.get("error_summary")}
        if raw["code"] is None and raw["summary"] is None:
            raw = None
    if raw is None:
        return True, None
    if not isinstance(raw, dict):
        return False, None
    code = raw.get("code")
    summary = raw.get("summary")
    if not isinstance(code, str) or _CODE_RE.fullmatch(code) is None:
        return False, None
    if summary is None:
        summary = ""
    if not isinstance(summary, str):
        return False, None
    summary = _neutralise(summary[:_PRESCRUB_CAP])
    summary = _relativise(summary, repo)
    return True, {"code": code, "summary": _clean_text(summary, SUMMARY_MAX)}


def _build_fields(repo: str | os.PathLike[str], type_: str, fields: dict[str, Any]) -> dict[str, Any] | None:
    """Allowlisted envelope fields, or None when any value is invalid."""
    unit_id = fields.get("unit_id")
    if type_ in UNIT_STATUS:
        if not isinstance(unit_id, str) or _UNIT_ID_RE.fullmatch(unit_id) is None:
            return None
    else:
        unit_id = None
    subcommand = fields.get("subcommand")
    if subcommand is not None and (not isinstance(subcommand, str) or _UNIT_ID_RE.fullmatch(subcommand) is None):
        return None
    workbook = fields.get("workbook")
    if workbook is not None:
        workbook = _valid_workbook(workbook)
        if workbook is None:
            return None
    workbooks = fields.get("workbooks")
    if workbooks is not None:
        if not isinstance(workbooks, list) or len(workbooks) > MAX_WORKBOOKS:
            return None
        workbooks = [_valid_workbook(w) for w in workbooks]
        if None in workbooks:
            return None
        workbooks = workbooks or None
    steps = fields.get("steps")
    if steps is not None:
        steps = _valid_steps(steps)
        if steps is None:
            return None
        if any(_scrub(step["workbook"]) != step["workbook"] for step in steps):
            return None
    record_id = fields.get("record_id")
    if record_id is not None and (not isinstance(record_id, str) or _RECORD_ID_RE.fullmatch(record_id) is None):
        return None
    for identity in (unit_id, subcommand, workbook, record_id, *(workbooks or ())):
        if identity is not None and _scrub(identity) != identity:
            return None
    duration = fields.get("duration_ms")
    if duration is not None and (not _is_int(duration) or duration < 0 or duration > _MAX_SEQ):
        return None
    ok, error = _build_error(fields, repo)
    if not ok:
        return None
    detail = _valid_detail(fields.get("detail"))
    if detail is False:
        return None
    parts: dict[str, Any] = {
        "unit_id": unit_id,
        "subcommand": subcommand,
        "workbook": workbook,
        "workbooks": workbooks,
        "record_id": record_id,
        "duration_ms": duration,
        "error": error,
        "detail": detail,
    }
    if steps is not None:
        parts["steps"] = steps
    return parts


def _encode(envelope: dict[str, Any]) -> bytes:
    return json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"


# --------------------------------------------------------------------------
# Log location, emit
# --------------------------------------------------------------------------


def log_path(repo: str | os.PathLike[str], run_id: str) -> Path | None:
    """``<repo>/.gsd/_events/<run_id>.jsonl``; None for an invalid run id."""
    if not _is_run_id(run_id):
        return None
    try:
        return Path(repo) / ".gsd" / "_events" / f"{run_id}.jsonl"
    except TypeError:
        return None


def _events_dir(repo: str | os.PathLike[str], create: bool) -> Path:
    """``<repo>/.gsd/_events`` with no symlink below the repo root.

    Raises FileNotFoundError when absent and ``create`` is false, _Refused
    for a symlink or a non-directory component.
    """
    current = Path(repo)
    for part in (".gsd", "_events"):
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            if not create:
                raise
            try:
                os.mkdir(current, 0o755)
            except FileExistsError:
                pass
            info = os.lstat(current)
        if stat.S_ISLNK(info.st_mode):
            raise _Refused("events directory path contains a symlink")
        if not stat.S_ISDIR(info.st_mode):
            raise _Refused("events directory path is not a directory")
    return current


def _lock(fd: int) -> bool:
    """Exclusive flock with a bounded wait; True when held or unsupported."""
    if fcntl is None:
        return True
    deadline = time.monotonic() + LOCK_TIMEOUT_S
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError as exc:
            if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                return True  # filesystem without flock: best effort
            if time.monotonic() > deadline:
                return False
            time.sleep(0.002)


def _max_seq(data: bytes, drop_first: bool) -> int | None:
    """Highest valid ``seq`` among the complete lines of ``data``."""
    lines = data.split(b"\n")
    if drop_first:
        lines = lines[1:]
    best = None
    for raw in lines:
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict):
            seq = obj.get("seq")
            if _is_int(seq) and 1 <= seq <= _MAX_SEQ:
                best = seq if best is None else max(best, seq)
    return best


def _read_range(fd: int, offset: int, length: int) -> bytes:
    chunks = []
    while length > 0:
        chunk = os.pread(fd, length, offset)
        if not chunk:
            break
        chunks.append(chunk)
        offset += len(chunk)
        length -= len(chunk)
    return b"".join(chunks)


def _tail_state(fd: int, size: int) -> tuple[int, bool]:
    """(last accepted seq, whether the file lacks a final newline)."""
    if size == 0:
        return 0, False
    window = min(size, TAIL_BYTES)
    tail = _read_range(fd, size - window, window)
    needs_newline = not tail.endswith(b"\n")
    best = _max_seq(tail, drop_first=window < size)
    if best is None and window < size:
        best = _max_seq(_read_range(fd, 0, size), drop_first=False)
    return (best or 0), needs_newline


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


class Emitter:
    """Appends events to one run's log. ``emit`` never raises."""

    def __init__(
        self, repo: str | os.PathLike[str], run_id: str, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self.repo = repo
        self.run_id = run_id
        self._clock = clock if clock is not None else _default_clock

    def _timestamp(self) -> str:
        moment = self._clock()
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def emit(self, type: str, **fields: object) -> bool:  # noqa: A002 - contract name
        """Append one event; False (and nothing written) on any failure."""
        try:
            return self._emit(type, fields)
        except Exception:
            return False

    def _emit(self, type_: str, fields: dict[str, Any]) -> bool:
        run_id = self.run_id
        if not _is_run_id(run_id):
            return False
        if not isinstance(type_, str) or type_ not in EVENT_TYPES:
            return False
        parts = _build_fields(self.repo, type_, fields)
        if parts is None:
            return False
        envelope = {"schema_version": SCHEMA_VERSION, "run_id": run_id, "type": type_, "ts": self._timestamp(), **parts}
        # Size check with the widest possible seq before touching the disk,
        # so a dropped event never leaves an empty log behind.
        widest = dict(envelope, seq=_MAX_SEQ, event_id=f"{run_id}:{_MAX_SEQ}")
        if len(_encode(widest)) > MAX_LINE_BYTES:
            return False
        directory = _events_dir(self.repo, create=True)
        flags = os.O_RDWR | os.O_APPEND | os.O_CREAT | _FLAG_NOFOLLOW | _FLAG_CLOEXEC | _FLAG_NONBLOCK
        fd = os.open(directory / f"{run_id}.jsonl", flags, 0o644)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return False
            if not _lock(fd):
                return False
            size = os.fstat(fd).st_size
            last, needs_newline = _tail_state(fd, size)
            seq = last + 1
            envelope["seq"] = seq
            envelope["event_id"] = f"{run_id}:{seq}"
            line = _encode(envelope)
            if len(line) > MAX_LINE_BYTES:
                return False
            # A truncated final line (no newline) is isolated, not extended.
            data = (b"\n" + line) if needs_newline else line
            if size + len(data) > MAX_LOG_BYTES:
                return False
            return os.write(fd, data) == len(data)
        finally:
            os.close(fd)


def emit(
    repo: str | os.PathLike[str],
    run_id: str,
    type: str,  # noqa: A002
    **fields: object,
) -> bool:
    """One-shot convenience over :class:`Emitter` with the same guarantees."""
    try:
        return Emitter(repo, run_id).emit(type, **fields)
    except Exception:
        return False


# --------------------------------------------------------------------------
# Reader
# --------------------------------------------------------------------------


def read_log(repo: str | os.PathLike[str], run_id: str) -> dict[str, Any]:
    """Parse one run's log. Never raises; problems land in ``error``."""
    out: dict[str, Any] = {"events": [], "invalid_lines": 0, "error": None, "exists": False}
    try:
        if not _is_run_id(run_id):
            out["error"] = "invalid run_id"
            return out
        try:
            directory = _events_dir(repo, create=False)
            path = directory / f"{run_id}.jsonl"
            info = os.lstat(path)
        except FileNotFoundError:
            return out
        except _Refused as exc:
            out["error"] = str(exc)
            return out
        out["exists"] = True
        if stat.S_ISLNK(info.st_mode):
            out["error"] = "log is a symlink"
            return out
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            out["error"] = "log is not a regular file"
            return out
        fd = os.open(path, os.O_RDONLY | _FLAG_NOFOLLOW | _FLAG_CLOEXEC | _FLAG_NONBLOCK)
        try:
            fstat = os.fstat(fd)
            if not stat.S_ISREG(fstat.st_mode) or fstat.st_nlink != 1:
                out["error"] = "log is not a regular file"
                return out
            if fstat.st_size > MAX_LOG_BYTES:
                out["error"] = "log exceeds 4 MiB cap"
                return out
            data = _read_range(fd, 0, MAX_LOG_BYTES + 1)
        finally:
            os.close(fd)
        if len(data) > MAX_LOG_BYTES:
            out["error"] = "log exceeds 4 MiB cap"
            return out
        text = data.decode("utf-8", errors="replace")
        for line in text.split("\n"):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except (ValueError, RecursionError):
                out["invalid_lines"] += 1
                continue
            if isinstance(obj, dict):
                out["events"].append(obj)
            else:
                out["invalid_lines"] += 1
        return out
    except Exception as exc:
        out["events"] = []
        out["error"] = f"cannot read event log: {type(exc).__name__}"
        return out


def list_runs(repo: str | os.PathLike[str], limit: int = 50) -> list[str]:
    """Run ids of valid ``*.jsonl`` regular files, newest first.

    Order is (mtime desc, name desc). Symlinks, directories, non-run files and
    invalid ids are ignored. ``limit`` caps the result; a non-int or ``limit
    <= 0`` yields ``[]``. An absent or unreadable ``.gsd/_events`` yields ``[]``.
    """
    if not _is_int(limit) or limit <= 0:
        return []
    try:
        directory = _events_dir(repo, create=False)
        found = []
        with os.scandir(directory) as entries:
            for entry in entries:
                name = entry.name
                if not name.endswith(".jsonl"):
                    continue
                run_id = name[: -len(".jsonl")]
                if not _is_run_id(run_id):
                    continue
                info = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    continue
                found.append((info.st_mtime_ns, run_id))
    except (OSError, _Refused):
        return []
    found.sort(reverse=True)
    return [run_id for _, run_id in found[:limit]]


def latest_run_id(repo: str | os.PathLike[str]) -> str | None:
    """Newest run id (see :func:`list_runs`), or None."""
    runs = list_runs(repo, 1)
    return runs[0] if runs else None


# --------------------------------------------------------------------------
# Reducer (pure: no clock, no IO)
# --------------------------------------------------------------------------


def _opt_str(value: object, limit: int, pattern: re.Pattern[str] | None = None) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    if pattern is not None and pattern.fullmatch(value) is None:
        return None
    return _clean_text(value, limit)


def _validate_event(run_id: str, raw: object) -> tuple[dict[str, Any] | None, tuple[str, str, bool] | None]:
    """(normalised event, None) | (None, (label, reason, unsupported))."""
    if not isinstance(raw, dict):
        return None, ("?", "not an object", False)
    seq = raw.get("seq")
    label = str(seq) if _is_int(seq) and 1 <= seq <= _MAX_SEQ else "?"
    version = raw.get("schema_version")
    if not _is_int(version) or version < 1:
        return None, (label, "missing or invalid schema_version", False)
    if version > SCHEMA_VERSION:
        return None, (label, f"unsupported schema_version (newer than {SCHEMA_VERSION})", True)
    if label == "?":
        return None, (label, "bad seq", False)
    type_ = raw.get("type")
    if not isinstance(type_, str) or type_ not in EVENT_TYPES:
        return None, (label, "bad type", False)
    if raw.get("run_id") != run_id:
        return None, (label, "run_id does not match the log", False)
    if raw.get("event_id") != f"{run_id}:{seq}":
        return None, (label, "bad event_id", False)
    unit_id = None
    if type_ in UNIT_STATUS:
        unit_id = raw.get("unit_id")
        if not isinstance(unit_id, str) or _UNIT_ID_RE.fullmatch(unit_id) is None:
            return None, (label, "bad unit_id", False)
    duration = raw.get("duration_ms")
    if not _is_int(duration) or duration < 0:
        duration = None
    error = raw.get("error")
    if isinstance(error, dict) and isinstance(error.get("code"), str) and _CODE_RE.fullmatch(error["code"]) is not None:
        summary = error.get("summary")
        error = {
            "code": error["code"],
            "summary": _clean_text(summary, SUMMARY_MAX) if isinstance(summary, str) else "",
        }
    else:
        error = None
    workbook = _valid_workbook(raw.get("workbook"))
    workbooks = _valid_workbooks(raw.get("workbooks"))
    steps = _valid_steps(raw.get("steps"))
    event: dict[str, Any] = {
        "seq": seq,
        "event_id": raw["event_id"],
        "type": type_,
        "ts": _opt_str(raw.get("ts"), 40),
        "unit_id": unit_id,
        "subcommand": _opt_str(raw.get("subcommand"), 41, _UNIT_ID_RE),
        "workbook": workbook,
        "workbooks": workbooks,
        "record_id": _opt_str(raw.get("record_id"), 121, _RECORD_ID_RE),
        "duration_ms": duration,
        "error": error,
    }
    if steps is not None:
        event["steps"] = steps
    return event, None


def _gap_problem(low: int, high: int) -> str:
    return f"missing seq {low}" if low == high else f"missing seq {low}-{high}"


def reduce_events(
    run_id: str, events: Iterable[object] | None, *, invalid_lines: int = 0, read_error: object = None
) -> dict[str, Any]:
    """Fold events into the run model (see the module docstring)."""
    try:
        items = list(events) if events is not None else []
    except TypeError:
        items = []
    ignored: set[str] = set()
    unsupported = False
    chosen: dict[str, tuple[str, dict[str, Any]]] = {}
    duplicates = 0
    for raw in items:
        event, refusal = _validate_event(run_id, raw)
        if event is None:
            label, reason, newer = cast("tuple[str, str, bool]", refusal)
            ignored.add(f"event {label} ignored: {reason}")
            unsupported = unsupported or newer
            continue
        canon = json.dumps(event, sort_keys=True)
        held = chosen.get(event["event_id"])
        if held is None:
            chosen[event["event_id"]] = (canon, event)
            continue
        duplicates += 1
        if canon < held[0]:
            chosen[event["event_id"]] = (canon, event)

    ordered = sorted((pair[1] for pair in chosen.values()), key=lambda e: (e["seq"], e["event_id"]))

    by_unit: dict[str, list[dict[str, Any]]] = {}
    started = finished = False
    for event in ordered:
        if event["type"] == "run.started":
            started = True
        elif event["type"] == "run.finished":
            finished = True
        else:
            by_unit.setdefault(event["unit_id"], []).append(event)

    counts = {"pending": 0, "running": 0, "succeeded": 0, "failed": 0, "parked": 0}
    units = []
    problems_orphan = []
    for unit_id in sorted(by_unit):
        history = by_unit[unit_id]
        last = history[-1]
        status = UNIT_STATUS[last["type"]]
        merged: dict[str, Any] = {
            "subcommand": None,
            "workbook": None,
            "workbooks": None,
            "steps": None,
            "record_id": None,
        }
        started_at = None
        for event in history:
            for key in merged:
                if event.get(key) is not None:
                    merged[key] = event[key]
            if event["type"] == "unit.started":
                started_at = event["ts"]
        orphan = not any(e["type"] in ("unit.bound", "unit.parked") for e in history)
        if orphan:
            problems_orphan.append(f"unit {unit_id}: events without unit.bound or unit.parked")
        if merged["workbooks"] is None:
            merged["workbooks"] = [merged["workbook"]] if merged["workbook"] else []
        counts[status] += 1
        units.append(
            {
                "unit_id": unit_id,
                "status": status,
                **merged,
                "error": last["error"],
                "started_at": started_at,
                "ended_at": last["ts"] if status in ("succeeded", "failed") else None,
                "duration_ms": last["duration_ms"],
                "last_seq": last["seq"],
                "orphan": orphan,
            }
        )

    gaps: list[list[int]] = []
    previous = 0
    for seq in sorted({e["seq"] for e in ordered}):
        if seq > previous + 1:
            gaps.append([previous + 1, seq - 1])
        previous = seq
    last_seq = previous

    invalid = invalid_lines if _is_int(invalid_lines) and invalid_lines > 0 else 0
    problems: list[str] = []
    if read_error:
        problems.append(f"read error: {_clean_text(str(read_error), 200)}")
    if invalid:
        problems.append(f"{invalid} invalid line(s) in the log")
    problems.extend(sorted(ignored))
    problems.extend(_gap_problem(low, high) for low, high in gaps)
    problems.extend(problems_orphan)
    if finished and (counts["pending"] or counts["running"]):
        problems.append("run finished with pending or running units")
    if len(problems) > MAX_PROBLEMS:
        extra = len(problems) - MAX_PROBLEMS
        problems = problems[:MAX_PROBLEMS] + [f"... and {extra} more"]

    if read_error:
        state = "error"
    elif unsupported and not ordered:
        state = "error"
    elif not ordered:
        state = "empty"
    elif gaps or invalid or problems_orphan or unsupported or ignored:
        state = "partial"
    elif finished:
        state = "partial" if counts["pending"] or counts["running"] else "complete"
    else:
        state = "live"

    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "state": state,
        "problems": problems,
        "unsupported_version": unsupported,
        "gaps": gaps,
        "events_seen": len(ordered),
        "duplicates": duplicates,
        "invalid_lines": invalid,
        "last_seq": last_seq,
        "started": started,
        "finished": finished,
        "counts": counts,
        "units": units,
    }


def load_model(repo: str | os.PathLike[str], run_id: str) -> dict[str, Any]:
    """``read_log`` folded through ``reduce_events``."""
    data = read_log(repo, run_id)
    return reduce_events(run_id, data["events"], invalid_lines=data["invalid_lines"], read_error=data["error"])


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


class _JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        _error(message)
        raise SystemExit(2)


def _build_parser() -> argparse.ArgumentParser:
    parser = _JsonArgumentParser(
        allow_abbrev=False,
        description="Versioned event log for /gsd-poteto fan-out dispatch.",
        epilog="Exit codes: show 0 empty/live/complete, 1 partial/error; "
        "emit 0 written, 1 not written; 2 usage. --self-test 0/1.",
    )
    parser.add_argument("--repo", default=".", help="repo root")
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    show = sub.add_parser("show", allow_abbrev=False, help="print the reducer model as JSON")
    show.add_argument("run_id", metavar="RUN_ID|latest")
    emit_p = sub.add_parser("emit", allow_abbrev=False, help="append one event")
    emit_p.add_argument("run_id", metavar="RUN_ID")
    emit_p.add_argument("type", metavar="TYPE")
    emit_p.add_argument("--unit-id")
    emit_p.add_argument("--subcommand")
    emit_p.add_argument("--workbook")
    emit_p.add_argument("--record-id")
    emit_p.add_argument("--duration-ms", type=int)
    emit_p.add_argument("--error-code")
    emit_p.add_argument("--error-summary")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command is None:
        _error("a command is required: show or emit (or --self-test)")
        return 2
    repo = Path(args.repo)
    if not repo.is_dir():
        _error(f"repo is not a directory: {args.repo}")
        return 2
    if args.command == "show":
        run_id = args.run_id
        if run_id == "latest":
            run_id = latest_run_id(repo)
            if run_id is None:
                _error("no event log found")
                return 1
        elif not _is_run_id(run_id):
            _error(f"invalid run id: {args.run_id!r}")
            return 2
        model = load_model(repo, run_id)
        print(json.dumps(model, indent=2, sort_keys=True))
        return 0 if model["state"] in ("empty", "live", "complete") else 1
    fields = {
        "unit_id": args.unit_id,
        "subcommand": args.subcommand,
        "workbook": args.workbook,
        "record_id": args.record_id,
        "duration_ms": args.duration_ms,
        "error_code": args.error_code,
        "error_summary": args.error_summary,
    }
    if emit(repo, args.run_id, args.type, **fields):
        return 0
    _error("event not written")
    return 1


# --------------------------------------------------------------------------
# Self test
# --------------------------------------------------------------------------


def _fixed_clock() -> datetime:
    return datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)


def _comparable(model: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in model.items() if key != "duplicates"}


def self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
        print(f"{'PASS' if cond else 'FAIL'}: {label}")
        if not cond:
            failures.append(label)

    canary = "sk-" + "A1b2C3d4E5f6G7h8I9j0"
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        em = Emitter(repo, "run-1", clock=_fixed_clock)
        written = [
            em.emit("run.started", detail={"units": 2}),
            em.emit("unit.bound", unit_id="u1", subcommand="alpha-fix", workbook="docs/a.md", record_id="run-a"),
            em.emit("unit.bound", unit_id="u2", subcommand="beta-build", workbook="docs/b.md", record_id="run-b"),
            em.emit("unit.started", unit_id="u1"),
            em.emit("unit.succeeded", unit_id="u1", duration_ms=12),
            em.emit(
                "unit.failed",
                unit_id="u2",
                error={
                    "code": "gate.fail",
                    "summary": f"\x1b[31mboom\x1b[0m {repo}/x.py {'pass' + 'word'}=hunter2 {canary}",
                },
            ),
            em.emit("run.finished", detail={"succeeded": 1, "failed": 1, "parked": 0, "pending": 0}),
        ]
        model = load_model(repo, "run-1")
        expect(
            all(written)
            and model["state"] == "complete"
            and model["counts"]["succeeded"] == 1
            and model["counts"]["failed"] == 1
            and model["last_seq"] == 7,
            "emit + read + reduce round trip",
        )
        log_bytes = cast(Path, log_path(repo, "run-1")).read_bytes()
        expect(
            canary.encode() not in log_bytes and b"hunter2" not in log_bytes and str(repo).encode() not in log_bytes,
            "secret canaries and absolute repo path absent from the log",
        )
        expect(
            b"\\u001b" not in log_bytes
            and b"\x1b" not in log_bytes
            and "?[31mboom" in model["units"][1]["error"]["summary"],
            "control characters neutralised",
        )

        jwt_payload = "eyJzdWIiOiJzZWxmdGVzdCJ9"
        jwt = ".".join(("eyJhbGciOiJIUzI1NiJ9", jwt_payload, "c2lnbmF0dXJlLWNhbmFyeQ"))
        basic = "c2VsZnRlc3Q6Y2FuYXJ5"
        em_scrub = Emitter(repo, "run-scrub", clock=_fixed_clock)
        wrote = [
            em_scrub.emit(
                "unit.failed", unit_id="u1", error={"code": "auth", "summary": f"Authorization: Basic {basic}"}
            ),
            em_scrub.emit("unit.failed", unit_id="u2", error={"code": "auth", "summary": f"rejected {jwt}"}),
            em_scrub.emit(
                "unit.failed",
                unit_id="u3",
                error={"code": "auth", "summary": "fetch https://user:urlcanary9@example.com/x"},
            ),
        ]
        scrub_bytes = cast(Path, log_path(repo, "run-scrub")).read_bytes()
        expect(
            all(wrote) and basic.encode() not in scrub_bytes and jwt_payload.encode() not in scrub_bytes,
            "Basic auth credential and JWT scrubbed from the log",
        )
        expect(
            b"urlcanary9" not in scrub_bytes and b"example.com" in scrub_bytes,
            "URL userinfo credential scrubbed, host kept",
        )

        events = read_log(repo, "run-1")["events"]
        rng = random.Random(7)
        shuffled = list(events) + rng.sample(events, 3)
        rng.shuffle(shuffled)
        again = reduce_events("run-1", shuffled)
        expect(
            _comparable(again) == _comparable(model) and again["duplicates"] == 3,
            "permutation and duplication invariance",
        )

        bad_repo = Path(tmp) / "bad"
        (bad_repo / ".gsd").mkdir(parents=True)
        (bad_repo / ".gsd" / "_events").write_text("not a dir", encoding="utf-8")
        expect(
            emit(bad_repo, "run-1", "run.started") is False
            and emit(repo, "bad id", "run.started") is False
            and emit(repo, "run-1", "nope") is False,
            "failure isolation: emit returns False, never raises",
        )

        raw = repo / ".gsd" / "_events" / "run-2.jsonl"
        first = json.dumps(
            {"schema_version": 1, "event_id": "run-2:1", "run_id": "run-2", "seq": 1, "type": "run.started"}
        )
        third = json.dumps(
            {"schema_version": 1, "event_id": "run-2:3", "run_id": "run-2", "seq": 3, "type": "run.finished"}
        )
        raw.write_text(f'{first}\n{third}\n{{"schema_version": 1, "ev', encoding="utf-8")
        gap_model = load_model(repo, "run-2")
        expect(
            gap_model["gaps"] == [[2, 2]] and gap_model["invalid_lines"] == 1 and gap_model["state"] == "partial",
            "gap and truncated final line handled",
        )
        expect(
            emit(repo, "run-2", "run.finished") is True and load_model(repo, "run-2")["last_seq"] == 4,
            "emit after a truncated line isolates it and continues",
        )

        procs = [
            subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    "import importlib.util,sys\n"
                    "s=importlib.util.spec_from_file_location('de',sys.argv[1])\n"
                    "m=importlib.util.module_from_spec(s);s.loader.exec_module(m)\n"
                    "r=[m.emit(sys.argv[2],'run-3','unit.started',"
                    "unit_id='w%s-%d'%(sys.argv[3],i)) for i in range(5)]\n"
                    "sys.exit(0 if all(r) else 1)",
                    str(Path(__file__).resolve()),
                    str(repo),
                    str(n),
                ]
            )
            for n in range(3)
        ]
        codes = [proc.wait(timeout=60) for proc in procs]
        seqs = sorted(e["seq"] for e in read_log(repo, "run-3")["events"])
        expect(codes == [0, 0, 0] and seqs == list(range(1, 16)), "concurrent emitters get unique contiguous seq")

    print("PASS" if not failures else f"FAILED: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
