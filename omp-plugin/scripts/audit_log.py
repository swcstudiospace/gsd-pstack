#!/usr/bin/env python3
"""Role-scoped audit log (Core 40 F19, with F9).

An append-only JSONL audit log at ``<root>/.gsd/_audit/audit.jsonl``.

* Every entry is chained AND keyed: ``digest`` is an HMAC-SHA256
  (domain ``audit:``) over the canonical entry, and ``prev_digest``
  names the previous entry's digest, so an entry cannot be recomputed
  or reordered without the key, and the auditor-role digest is not an
  offline hash oracle over the entry's fields.
* A signed HEAD anchor (``head.json``: latest seq + digest, HMAC'd)
  is rewritten on every append. ``verify`` checks the log against the
  anchor, so tail truncation -- invisible to a bare chain check --
  fails verification.
* Appends hold an exclusive ``flock`` across read-tail + append +
  anchor update, so concurrent writers cannot fork the chain.
* Exports are role-scoped; the role views are DISJOINT by field set
  beyond the shared ``seq``/``run_id`` identity keys: ``operator``
  sees event/actor/at, ``auditor`` sees digest/signature/prev_digest,
  ``public`` sees identity only.

A corrupt line (bad JSON, non-object) is an AuditError on read and a
verification failure on verify -- never an unhandled exception. An
absent log does NOT verify by default (absence is indistinguishable
from deletion); ``allow_empty`` is the explicit fresh-root opt-in.
Appends read, lock and write through one anchored dir fd, and an
anchor left behind by a crash mid-append is repaired from the
verified tail instead of wedging the log.

CLI::

    audit_log.py append --root R --event E --run-id ID --actor A [--detail JSON] [--key-file F]
    audit_log.py export --root R --role ROLE
    audit_log.py verify --root R [--key-file F]
    audit_log.py --self-test

Exit codes: 0 ok / verified, 1 verification failure or refusal, 2 usage.
Standard library only.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import hmac
import importlib.util
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2

ROLE_FIELDS: dict[str, tuple[str, ...]] = {
    "operator": ("seq", "run_id", "event", "actor", "at"),
    "auditor": ("seq", "run_id", "digest", "signature", "prev_digest"),
    "public": ("seq", "run_id"),
}
SHARED_KEYS = frozenset({"seq", "run_id"})
DOMAIN = b"audit:"


def _load_sibling(name: str) -> Any:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"audit_log_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load sibling module: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


signing = _load_sibling("record_signing")


class AuditError(ValueError):
    """The audit log is corrupt or violates the contract."""


def log_path(root: Any) -> Path:
    return Path(root) / ".gsd" / "_audit" / "audit.jsonl"


def head_path(root: Any) -> Path:
    return Path(root) / ".gsd" / "_audit" / "head.json"


@contextmanager
def _locked(dir_fd: int) -> Iterator[None]:
    import fcntl

    # The lock file is opened through the anchored dir fd with
    # O_NOFOLLOW, like the log and head: a planted symlink at the
    # lock path cannot redirect it.
    try:
        fd = os.open("audit.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AuditError("refusing to lock through a symlinked audit.lock") from exc
        raise
    with os.fdopen(fd, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _canonical(entry: dict[str, Any]) -> bytes:
    body = {k: v for k, v in entry.items() if k not in ("digest", "signature")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _safe_eq(a: Any, b: str) -> bool:
    """compare_digest that never raises on non-ASCII / non-str input."""
    if not isinstance(a, str):
        return False
    return hmac.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("ascii"))


def _digest(entry: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, DOMAIN + _canonical(entry), hashlib.sha256).hexdigest()


def read_entries(root: Any) -> list[dict[str, Any]]:
    """All entries, read through the anchored audit dir fd (the same
    O_NOFOLLOW path appends and verification use -- a symlinked
    audit.jsonl cannot redirect this read)."""
    try:
        dir_fd = _audit_dir_fd(root, create=False)
    except FileNotFoundError:
        return []
    try:
        return _read_entries_at(dir_fd)
    finally:
        os.close(dir_fd)


def _audit_dir_fd(root: Any, *, create: bool = True) -> int:
    """Open ``<root>/.gsd/_audit`` as a dir fd (creating it if asked).

    The components below the root are opened with O_NOFOLLOW against
    anchored fds, so a planted symlink for ``.gsd`` or ``_audit`` (or
    one swapped in later) cannot redirect the privileged append; the
    operator-named root itself is taken as given.
    """
    if create:
        Path(root).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(root), os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in (".gsd", "_audit"):
            try:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(part, 0o755, dir_fd=fd)
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise AuditError(f"audit dir path crosses a symlink or non-directory at {part!r}") from exc
                raise
            os.close(fd)
            fd = next_fd
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    return fd


def _read_entries_at(dir_fd: int) -> list[dict[str, Any]]:
    """read_entries through the anchored dir fd (O_NOFOLLOW): the read
    and the append that follows it anchor to the SAME directory, so a
    path swapped between them cannot fork the chain."""
    try:
        fd = os.open("audit.jsonl", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
    except FileNotFoundError:
        return []
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AuditError("refusing to read a symlinked audit log") from exc
        raise
    with os.fdopen(fd, encoding="utf-8") as fh:
        try:
            text = fh.read()
        except UnicodeDecodeError as exc:
            raise AuditError(f"audit log is not readable UTF-8: {exc}") from exc
    entries: list[dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise AuditError(f"audit log line {lineno} is not valid JSON: {exc}") from exc
        if not isinstance(entry, dict):
            raise AuditError(f"audit log line {lineno} is not a JSON object")
        entries.append(entry)
    return entries


def _head_signature(head: dict[str, Any], key: bytes) -> str:
    body = {"seq": head.get("seq"), "digest": head.get("digest")}
    return hmac.new(key, DOMAIN + json.dumps(body, sort_keys=True).encode("utf-8"), hashlib.sha256).hexdigest()


def _read_head_at(dir_fd: int, key: bytes) -> dict[str, Any]:
    """Load the head anchor for APPEND, through the anchored dir fd:
    malformed, unsigned or badly signed anchors are an AuditError --
    appends never proceed over an anchor they cannot verify, and a
    SYMLINKED anchor fails here, before any log mutation, instead of
    passing a pathname read and failing the anchored write after it.
    (verify_log reports the same states as verification failures.)"""
    try:
        fd = os.open("head.json", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AuditError("refusing to read a symlinked head anchor") from exc
        raise AuditError(f"head anchor unreadable: {exc}") from exc
    try:
        fh = os.fdopen(fd, encoding="utf-8")
    except OSError as exc:
        try:
            os.close(fd)
        except OSError:
            pass
        raise AuditError(f"head anchor unreadable: {exc}") from exc
    with fh:
        try:
            head: Any = json.loads(fh.read())
        except (ValueError, OSError, RecursionError) as exc:
            raise AuditError(f"head anchor unreadable: {exc}") from exc
    if not isinstance(head, dict):
        raise AuditError("head anchor is not a JSON object")
    if (
        not isinstance(head.get("seq"), int)
        or isinstance(head.get("seq"), bool)
        or not isinstance(head.get("digest"), str)
    ):
        raise AuditError("head anchor seq/digest have the wrong types")
    if not _safe_eq(head.get("signature"), _head_signature(head, key)):
        raise AuditError("head anchor signature fails verification; refusing to append")
    return head


def _verify_chain(entries: list[dict[str, Any]], key: bytes) -> str | None:
    """Recompute the whole chain; return a failure reason or None.

    Used by verify_log (as the verdict) and by append_entry (which
    refuses to extend a chain that does not recompute -- comparing
    only the stored tail fields would let a tampered earlier entry
    ride under an intact tail).
    """
    prev = "GENESIS"
    for position, entry in enumerate(entries, start=1):
        if entry.get("seq") != position:
            return f"seq continuity broken at position {position}: entry seq is {entry.get('seq')}"
        try:
            digest = _digest(entry, key)
            expected_sig = hmac.new(key, DOMAIN + digest.encode("ascii"), hashlib.sha256).hexdigest()
        except (ValueError, TypeError, AttributeError) as exc:
            return f"entry at seq {entry.get('seq')} cannot be canonicalised: {exc}"
        if entry.get("prev_digest") != prev:
            return f"chain broken at seq {entry.get('seq')}"
        if not _safe_eq(entry.get("digest"), digest):
            return f"digest mismatch at seq {entry.get('seq')}"
        if not _safe_eq(entry.get("signature"), expected_sig):
            return f"signature fails at seq {entry.get('seq')}"
        prev = entry["digest"]
    return None


def _anchor_repairable(entries: list[dict[str, Any]], head: dict[str, Any], key: bytes) -> bool:
    """True when the log tail runs AHEAD of the anchor but every entry
    past it chain-verifies: the signature of a crash between the log
    append and the anchor rewrite. Such an anchor can be rewritten
    from the verified tail; anything else (truncation, forgery) is
    not repairable and stays refused."""
    seq = head.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1 or seq > len(entries):
        return False
    if entries[seq - 1].get("digest") != head.get("digest"):
        return False
    prev = head["digest"]
    for entry in entries[seq:]:
        try:
            digest = _digest(entry, key)
            expected_sig = hmac.new(key, DOMAIN + digest.encode("ascii"), hashlib.sha256).hexdigest()
        except (ValueError, TypeError, AttributeError):
            return False
        if entry.get("prev_digest") != prev or not _safe_eq(entry.get("digest"), digest):
            return False
        if not _safe_eq(entry.get("signature"), expected_sig):
            return False
        prev = entry["digest"]
    return True


def _write_head(dir_fd: int, entry: dict[str, Any], key: bytes) -> None:
    head = {"seq": entry["seq"], "digest": entry["digest"]}
    head["signature"] = hmac.new(
        key, DOMAIN + json.dumps(head, sort_keys=True).encode("utf-8"), hashlib.sha256
    ).hexdigest()
    payload = json.dumps(head, indent=2, sort_keys=True) + "\n"
    tmp_name = f".head.json.{os.getpid()}.tmp"
    try:
        fd = os.open(tmp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AuditError("refusing to write the head anchor through a symlink") from exc
        raise
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        # Atomic rename (replaces even a planted symlink at the leaf
        # instead of writing through it), then fsync the directory.
        os.replace(tmp_name, "head.json", src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        os.fsync(dir_fd)
    except BaseException:
        try:
            os.unlink(tmp_name, dir_fd=dir_fd)
        except OSError:
            pass
        raise


def _exists_at(dir_fd: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def append_entry(root: Any, event: str, run_id: str, actor: str, key: bytes, detail: Any = None) -> dict[str, Any]:
    dir_fd = _audit_dir_fd(root)
    try:
        with _locked(dir_fd):
            # Entries and anchor are read through the SAME anchored
            # dir fd the append writes through: no path re-resolution
            # between the check and the mutation.
            entries = _read_entries_at(dir_fd)
            head_exists = _exists_at(dir_fd, "head.json")
            if entries:
                chain_problem = _verify_chain(entries, key)
                if chain_problem is not None:
                    raise AuditError(f"existing log does not verify ({chain_problem}); refusing to append")
                if not head_exists:
                    raise AuditError("head anchor missing; refusing to append over an unanchored log")
                head = _read_head_at(dir_fd, key)
                if head.get("seq") != entries[-1].get("seq") or head.get("digest") != entries[-1].get("digest"):
                    if _anchor_repairable(entries, head, key):
                        # Crash between the log append and the anchor
                        # rewrite: the tail past the anchor verifies,
                        # so re-anchor from it and proceed.
                        _write_head(dir_fd, entries[-1], key)
                    else:
                        raise AuditError("head anchor does not match the log tail (truncation?); refusing to append")
            elif head_exists:
                # An anchor with an empty log means the log was
                # truncated away under its anchor: never bless that by
                # appending over it.
                _read_head_at(dir_fd, key)
                raise AuditError("head anchor exists but the log is empty (truncated?); refusing to append")
            entry: dict[str, Any] = {
                "seq": len(entries) + 1,
                "event": event,
                "run_id": run_id,
                "actor": actor,
                "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "detail": detail,
                "prev_digest": entries[-1]["digest"] if entries else "GENESIS",
            }
            entry["digest"] = _digest(entry, key)
            entry["signature"] = hmac.new(key, DOMAIN + entry["digest"].encode("utf-8"), hashlib.sha256).hexdigest()
            try:
                fd = os.open(
                    "audit.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd
                )
            except OSError as exc:
                if exc.errno == errno.ELOOP:
                    raise AuditError("refusing to append through a symlinked audit log") from exc
                raise
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            _write_head(dir_fd, entry, key)
            return entry
    finally:
        os.close(dir_fd)


def verify_log(
    root: Any,
    key: bytes,
    *,
    expected_seq: int | None = None,
    expected_digest: str | None = None,
    allow_empty: bool = False,
) -> dict[str, Any]:
    """Verify chain, signatures and the head anchor.

    ``expected_seq`` / ``expected_digest`` let a caller pin the tail
    from an external record: the co-located head anchor alone cannot
    detect a rollback that replaces log and anchor together.

    An ABSENT log (no entries, no anchor) does NOT verify by default:
    it is indistinguishable from a deleted one. ``allow_empty`` is the
    explicit opt-in for a genuinely fresh root.
    """
    pin_supplied = expected_seq is not None or expected_digest is not None
    try:
        dir_fd = _audit_dir_fd(root, create=False)
    except FileNotFoundError:
        dir_fd = None
    except (OSError, AuditError) as exc:
        return {"verified": False, "entries": 0, "reason": f"audit path is blocked, not absent: {exc}"}
    if dir_fd is None:
        if pin_supplied:
            return {
                "verified": False,
                "entries": 0,
                "reason": "no audit log present to match the externally pinned expectation",
            }
        if allow_empty:
            return {"verified": True, "entries": 0, "reason": "no audit log present (allow_empty)"}
        return {
            "verified": False,
            "entries": 0,
            "reason": "no audit log present: an absent log is indistinguishable from a deleted one",
        }
    try:
        try:
            entries = _read_entries_at(dir_fd)
        except (AuditError, OSError) as exc:
            return {"verified": False, "entries": 0, "reason": str(exc)}
        head_exists = _exists_at(dir_fd, "head.json")
        if not entries and not head_exists:
            if pin_supplied:
                return {
                    "verified": False,
                    "entries": 0,
                    "reason": "no audit log present to match the externally pinned expectation",
                }
            if allow_empty:
                return {"verified": True, "entries": 0, "reason": "empty audit log (allow_empty)"}
            return {
                "verified": False,
                "entries": 0,
                "reason": "no audit log present: an absent log is indistinguishable from a deleted one",
            }
        chain_problem = _verify_chain(entries, key)
        if chain_problem is not None:
            return {"verified": False, "entries": len(entries), "reason": chain_problem}
        if entries or head_exists:
            if not head_exists:
                return {"verified": False, "entries": len(entries), "reason": "head anchor missing"}
            try:
                head = _read_head_at(dir_fd, key)
            except AuditError as exc:
                return {"verified": False, "entries": len(entries), "reason": str(exc)}
            tail = entries[-1] if entries else None
            if tail is None or head.get("seq") != tail.get("seq") or head.get("digest") != tail.get("digest"):
                return {
                    "verified": False,
                    "entries": len(entries),
                    "reason": "log tail does not match the head anchor (truncation or unanchored append)",
                }
        if expected_seq is not None or expected_digest is not None:
            tail = entries[-1] if entries else {}
            if (expected_seq is not None and tail.get("seq") != expected_seq) or (
                expected_digest is not None and tail.get("digest") != expected_digest
            ):
                return {
                    "verified": False,
                    "entries": len(entries),
                    "reason": "log tail does not match the externally pinned expectation",
                }
        return {"verified": True, "entries": len(entries), "reason": "ok"}
    finally:
        os.close(dir_fd)


def export_role(root: Any, role: str) -> list[dict[str, Any]]:
    if role not in ROLE_FIELDS:
        raise ValueError(f"unknown role {role!r}; roles: {sorted(ROLE_FIELDS)}")
    fields = ROLE_FIELDS[role]
    try:
        dir_fd = _audit_dir_fd(root, create=False)
    except FileNotFoundError:
        return []
    try:
        entries = _read_entries_at(dir_fd)
    finally:
        os.close(dir_fd)
    return [{k: e[k] for k in fields if k in e} for e in entries]


def views_disjoint() -> bool:
    sets = {role: set(f) - SHARED_KEYS for role, f in ROLE_FIELDS.items()}
    roles = sorted(sets)
    return all(not (sets[a] & sets[b]) for i, a in enumerate(roles) for b in roles[i + 1 :])


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    key = b"self-test-key-0123456789abcdef"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        append_entry(root, "run.created", "run-1", "runner", key, {"tool": "fixture"})
        append_entry(root, "killswitch.engaged", "run-1", "operator", key)
        out = verify_log(root, key)
        checks.append(("signed log verifies", out["verified"] is True))
        views = {role: export_role(root, role) for role in ROLE_FIELDS}
        checks.append(("role views disjoint beyond seq/run_id", views_disjoint()))
        checks.append(
            (
                "auditor view carries signatures, no actor",
                all("signature" in v and "actor" not in v for v in views["auditor"]),
            )
        )
        checks.append(
            (
                "public view carries no digest/signature",
                all("digest" not in v and "signature" not in v for v in views["public"]),
            )
        )
        root2 = Path(td) / "copy"
        (root2 / ".gsd" / "_audit").mkdir(parents=True)
        text = log_path(root).read_text(encoding="utf-8").replace("run.created", "run.forged!")
        log_path(root2).write_text(text, encoding="utf-8")
        checks.append(("tampered copy fails verification", verify_log(root2, key)["verified"] is False))
        checks.append(
            ("wrong key fails verification", verify_log(root, b"wrong-key-0123456789abcdef00")["verified"] is False)
        )
        # Tail truncation: drop the last entry; the head anchor catches it.
        lines = log_path(root).read_text(encoding="utf-8").splitlines()
        root3 = Path(td) / "trunc"
        (root3 / ".gsd" / "_audit").mkdir(parents=True)
        log_path(root3).write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
        head_path(root3).write_text(head_path(root).read_text(encoding="utf-8"), encoding="utf-8")
        checks.append(("tail truncation fails verification", verify_log(root3, key)["verified"] is False))
        # Corrupt line: failure, not an exception.
        log_path(root3).write_text("not json\n", encoding="utf-8")
        checks.append(("corrupt log fails verification cleanly", verify_log(root3, key)["verified"] is False))
        # A head anchor whose signature was tampered blocks appends.
        root4 = Path(td) / "headtamper"
        append_entry(root4, "run.created", "run-1", "runner", key)
        head = json.loads(head_path(root4).read_text(encoding="utf-8"))
        head["seq"] = 99
        head_path(root4).write_text(json.dumps(head), encoding="utf-8")
        try:
            append_entry(root4, "run.created", "run-1", "runner", key)
            checks.append(("append over tampered head anchor refused", False))
        except AuditError:
            checks.append(("append over tampered head anchor refused", True))
        # A log emptied under its anchor blocks appends too.
        log_path(root4).write_text("", encoding="utf-8")
        head = json.loads(head_path(root).read_text(encoding="utf-8"))
        head_path(root4).write_text(json.dumps(head), encoding="utf-8")
        try:
            append_entry(root4, "run.created", "run-1", "runner", key)
            checks.append(("append over emptied log refused", False))
        except AuditError:
            checks.append(("append over emptied log refused", True))
        # A lone-surrogate entry fails verification, never raises.
        root5 = Path(td) / "surrogate"
        append_entry(root5, "run.created", "run-1", "runner", key)
        with log_path(root5).open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {"seq": 2, "event": "x\ud800y", "digest": "0" * 64, "signature": "0" * 64, "prev_digest": "0" * 64}
                )
                + "\n"
            )
        checks.append(("surrogate entry fails verification cleanly", verify_log(root5, key)["verified"] is False))
        # An absent log does not verify by default; allow_empty is the opt-in.
        root6 = Path(td) / "fresh"
        checks.append(("absent log does not verify by default", verify_log(root6, key)["verified"] is False))
        checks.append(
            ("absent log verifies only with allow_empty", verify_log(root6, key, allow_empty=True)["verified"] is True)
        )
        # A symlinked head anchor fails the append BEFORE any mutation.
        root7 = Path(td) / "linkhead"
        append_entry(root7, "run.created", "run-1", "runner", key)
        genuine = head_path(root7).read_text(encoding="utf-8")
        elsewhere = Path(td) / "elsewhere-head.json"
        elsewhere.write_text(genuine, encoding="utf-8")
        head_path(root7).unlink()
        head_path(root7).symlink_to(elsewhere)
        before = log_path(root7).read_text(encoding="utf-8")
        try:
            append_entry(root7, "run.created", "run-1", "runner", key)
            checks.append(("symlinked head refused before mutation", False))
        except AuditError:
            checks.append(
                ("symlinked head refused before mutation", log_path(root7).read_text(encoding="utf-8") == before)
            )
        # A rolled-back (stale but genuine) anchor is repaired from the
        # verified tail on the next append, not a wedge.
        root8 = Path(td) / "repair"
        append_entry(root8, "run.created", "run-1", "runner", key)
        head1 = head_path(root8).read_text(encoding="utf-8")
        append_entry(root8, "run.updated", "run-1", "runner", key)
        head_path(root8).write_text(head1, encoding="utf-8")
        append_entry(root8, "run.updated", "run-1", "runner", key)
        checks.append(("stale anchor repaired from verified tail", verify_log(root8, key)["verified"] is True))
        tail = read_entries(root)[-1]
        checks.append(
            (
                "digest-only external pin verifies",
                verify_log(root, key, expected_digest=tail["digest"])["verified"] is True,
            )
        )
        checks.append(
            ("seq-only external pin verifies", verify_log(root, key, expected_seq=tail["seq"])["verified"] is True)
        )
        # Tampering with an EARLIER entry (tail intact) blocks appends:
        # append recomputes the whole chain, not just the tail fields.
        root9 = Path(td) / "midforge"
        append_entry(root9, "run.created", "run-1", "runner", key)
        append_entry(root9, "run.updated", "run-1", "runner", key)
        lines = log_path(root9).read_text(encoding="utf-8").splitlines()
        lines[0] = lines[0].replace("runner", "forger")
        log_path(root9).write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            append_entry(root9, "run.updated", "run-1", "runner", key)
            checks.append(("append over tampered earlier entry refused", False))
        except AuditError:
            checks.append(("append over tampered earlier entry refused", True))
        # F-33: head.json as a DIRECTORY is a verdict, not an exception.
        root10 = Path(td) / "dirhead"
        append_entry(root10, "run.created", "run-1", "runner", key)
        head_path(root10).unlink()
        head_path(root10).mkdir()
        checks.append(("directory head anchor is a verdict", verify_log(root10, key)["verified"] is False))
        # F-35: a pin outranks allow_empty on an absent log.
        checks.append(
            (
                "pin beats allow_empty on absent log",
                verify_log(Path(td) / "nothere", key, expected_seq=1, allow_empty=True)["verified"] is False,
            )
        )
        # F-36: export over a symlinked .gsd fails loud, not empty.
        root11 = Path(td) / "explink"
        append_entry(root11, "run.created", "run-1", "runner", key)
        elsewhere = Path(td) / "elsewhere-audit"
        (root11 / ".gsd" / "_audit").rename(elsewhere)
        (root11 / ".gsd" / "_audit").symlink_to(elsewhere, target_is_directory=True)
        try:
            export_role(root11, "auditor")
            checks.append(("export over symlinked audit dir raises", False))
        except AuditError:
            checks.append(("export over symlinked audit dir raises", True))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_FAIL


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("append")
    p.add_argument("--root", default=".")
    p.add_argument("--event", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--detail")
    p.add_argument("--key-file")
    p = sub.add_parser("export")
    p.add_argument("--root", default=".")
    p.add_argument("--role", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--root", default=".")
    p.add_argument("--key-file")
    p.add_argument("--expected-seq", type=int)
    p.add_argument("--expected-digest")
    p.add_argument("--allow-empty", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.cmd:
        ap.print_usage()
        return EXIT_USAGE
    try:
        if args.cmd == "export":
            print(json.dumps(export_role(args.root, args.role), indent=2, sort_keys=True))
            return EXIT_OK
        key = signing.load_key(args.key_file)
        if args.cmd == "append":
            detail = json.loads(args.detail) if args.detail else None
            out = append_entry(args.root, args.event, args.run_id, args.actor, key, detail)
            print(json.dumps(out, indent=2, sort_keys=True))
            return EXIT_OK
        out = verify_log(
            args.root,
            key,
            expected_seq=args.expected_seq,
            expected_digest=args.expected_digest,
            allow_empty=args.allow_empty,
        )
        print(json.dumps(out, indent=2, sort_keys=True))
        return EXIT_OK if out["verified"] else EXIT_FAIL
    except Exception as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
