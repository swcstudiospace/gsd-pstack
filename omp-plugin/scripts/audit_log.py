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
verification failure on verify -- never an unhandled exception.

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
def _locked(root: Any) -> Iterator[None]:
    import fcntl

    lock_path = Path(root) / ".gsd" / "_audit" / "audit.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as fh:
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
    path = log_path(root)
    if not path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise AuditError(f"audit log is not readable UTF-8: {exc}") from exc
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError as exc:
            raise AuditError(f"audit log line {lineno} is not valid JSON: {exc}") from exc
        if not isinstance(entry, dict):
            raise AuditError(f"audit log line {lineno} is not a JSON object")
        entries.append(entry)
    return entries


def _audit_dir_fd(root: Any) -> int:
    """Open ``<root>/.gsd/_audit`` as a dir fd, creating it if needed.

    The components below the root are opened with O_NOFOLLOW against
    anchored fds, so a planted symlink for ``.gsd`` or ``_audit`` (or
    one swapped in later) cannot redirect the privileged append; the
    operator-named root itself is taken as given.
    """
    Path(root).mkdir(parents=True, exist_ok=True)
    fd = os.open(Path(root), os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in (".gsd", "_audit"):
            try:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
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


def _head_signature(head: dict[str, Any], key: bytes) -> str:
    body = {"seq": head.get("seq"), "digest": head.get("digest")}
    return hmac.new(key, DOMAIN + json.dumps(body, sort_keys=True).encode("utf-8"), hashlib.sha256).hexdigest()


def _read_head(root: Any, key: bytes) -> dict[str, Any]:
    """Load the head anchor for APPEND: malformed, unsigned or badly
    signed anchors are an AuditError -- appends never proceed over an
    anchor they cannot verify (verify_log reports the same states as
    verification failures instead)."""
    hp = head_path(root)
    try:
        head: Any = json.loads(hp.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AuditError(f"head anchor unreadable: {exc}") from exc
    if not isinstance(head, dict):
        raise AuditError("head anchor is not a JSON object")
    if not _safe_eq(head.get("signature"), _head_signature(head, key)):
        raise AuditError("head anchor signature fails verification; refusing to append")
    return head


def _write_head(dir_fd: int, entry: dict[str, Any], key: bytes) -> None:
    head = {"seq": entry["seq"], "digest": entry["digest"]}
    head["signature"] = hmac.new(
        key, DOMAIN + json.dumps(head, sort_keys=True).encode("utf-8"), hashlib.sha256
    ).hexdigest()
    try:
        fd = os.open("head.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise AuditError("refusing to write the head anchor through a symlink") from exc
        raise
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(head, indent=2, sort_keys=True) + "\n")


def append_entry(root: Any, event: str, run_id: str, actor: str, key: bytes, detail: Any = None) -> dict[str, Any]:
    dir_fd = _audit_dir_fd(root)
    try:
        with _locked(root):
            entries = read_entries(root)
            if entries:
                if not head_path(root).is_file():
                    raise AuditError("head anchor missing; refusing to append over an unanchored log")
                head = _read_head(root, key)
                if head.get("seq") != entries[-1].get("seq") or head.get("digest") != entries[-1].get("digest"):
                    raise AuditError("head anchor does not match the log tail (truncation?); refusing to append")
            elif head_path(root).is_file():
                # An anchor with an empty log means the log was
                # truncated away under its anchor: never bless that by
                # appending over it.
                _read_head(root, key)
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
            _write_head(dir_fd, entry, key)
            return entry
    finally:
        os.close(dir_fd)


def verify_log(
    root: Any, key: bytes, *, expected_seq: int | None = None, expected_digest: str | None = None
) -> dict[str, Any]:
    """Verify chain, signatures and the head anchor.

    ``expected_seq`` / ``expected_digest`` let a caller pin the tail
    from an external record: the co-located head anchor alone cannot
    detect a rollback that replaces log and anchor together.
    """
    try:
        entries = read_entries(root)
    except AuditError as exc:
        return {"verified": False, "entries": 0, "reason": str(exc)}
    prev = "GENESIS"
    for entry in entries:
        try:
            # Recompute from the entry's own fields; a field that cannot
            # be canonicalised (lone surrogates, exotic types) is a
            # verification failure, never an exception escaping verify.
            digest = _digest(entry, key)
            expected_sig = hmac.new(key, DOMAIN + digest.encode("ascii"), hashlib.sha256).hexdigest()
        except (ValueError, TypeError, AttributeError) as exc:
            return {
                "verified": False,
                "entries": len(entries),
                "reason": f"entry at seq {entry.get('seq')} cannot be canonicalised: {exc}",
            }
        if entry.get("prev_digest") != prev:
            return {"verified": False, "entries": len(entries), "reason": f"chain broken at seq {entry.get('seq')}"}
        if not _safe_eq(entry.get("digest"), digest):
            return {"verified": False, "entries": len(entries), "reason": f"digest mismatch at seq {entry.get('seq')}"}
        if not _safe_eq(entry.get("signature"), expected_sig):
            return {"verified": False, "entries": len(entries), "reason": f"signature fails at seq {entry.get('seq')}"}
        prev = entry["digest"]
    hp = head_path(root)
    if entries or hp.is_file():
        if not hp.is_file():
            return {"verified": False, "entries": len(entries), "reason": "head anchor missing"}
        try:
            head = json.loads(hp.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return {"verified": False, "entries": len(entries), "reason": f"head anchor unreadable: {exc}"}
        if not isinstance(head, dict):
            return {"verified": False, "entries": len(entries), "reason": "head anchor malformed"}
        body = {"seq": head.get("seq"), "digest": head.get("digest")}
        expected = hmac.new(key, DOMAIN + json.dumps(body, sort_keys=True).encode("utf-8"), hashlib.sha256).hexdigest()
        if not _safe_eq(head.get("signature"), expected):
            return {"verified": False, "entries": len(entries), "reason": "head anchor signature fails"}
        tail = entries[-1] if entries else None
        if tail is None or head.get("seq") != tail.get("seq") or head.get("digest") != tail.get("digest"):
            return {
                "verified": False,
                "entries": len(entries),
                "reason": "log tail does not match the head anchor (truncation or unanchored append)",
            }
    if expected_seq is not None or expected_digest is not None:
        tail = entries[-1] if entries else {}
        if tail.get("seq") != expected_seq or (expected_digest is not None and tail.get("digest") != expected_digest):
            return {
                "verified": False,
                "entries": len(entries),
                "reason": "log tail does not match the externally pinned expectation",
            }
    return {"verified": True, "entries": len(entries), "reason": "ok"}


def export_role(root: Any, role: str) -> list[dict[str, Any]]:
    if role not in ROLE_FIELDS:
        raise ValueError(f"unknown role {role!r}; roles: {sorted(ROLE_FIELDS)}")
    fields = ROLE_FIELDS[role]
    return [{k: e[k] for k in fields if k in e} for e in read_entries(root)]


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
        out = verify_log(args.root, key, expected_seq=args.expected_seq, expected_digest=args.expected_digest)
        print(json.dumps(out, indent=2, sort_keys=True))
        return EXIT_OK if out["verified"] else EXIT_FAIL
    except Exception as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
