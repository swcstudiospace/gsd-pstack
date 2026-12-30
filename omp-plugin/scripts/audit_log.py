#!/usr/bin/env python3
"""Role-scoped audit log (Core 40 F19, with F9).

An append-only JSONL audit log at ``<root>/.gsd/_audit/audit.jsonl``.
Every entry is hash-chained (``prev_digest``/``digest``, like the
lifecycle bus) AND HMAC-signed with the Core signing key (via
``record_signing.load_key``), so an exported log can be verified and a
tampered entry fails.

Exports are role-scoped and the role views are DISJOINT by field set
(beyond the shared ``seq``/``run_id`` identity keys):

* ``operator``: seq, run_id, event, actor, at
* ``auditor``:  seq, run_id, digest, signature
* ``public``:   seq, run_id (identity only)

``verify`` recomputes the chain and every signature over the FULL log;
role exports carry exactly their role's fields, nothing more.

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
import hashlib
import hmac
import importlib.util
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2

ROLE_FIELDS: dict[str, tuple[str, ...]] = {
    "operator": ("seq", "run_id", "event", "actor", "at"),
    "auditor": ("seq", "run_id", "digest", "signature"),
    "public": ("seq", "run_id"),
}
SHARED_KEYS = frozenset({"seq", "run_id"})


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


def log_path(root: Any) -> Path:
    return Path(root) / ".gsd" / "_audit" / "audit.jsonl"


def _canonical(entry: dict[str, Any]) -> bytes:
    body = {k: v for k, v in entry.items() if k not in ("digest", "signature")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def read_entries(root: Any) -> list[dict[str, Any]]:
    path = log_path(root)
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(json.loads(line))
    return entries


def append_entry(root: Any, event: str, run_id: str, actor: str, key: bytes, detail: Any = None) -> dict[str, Any]:
    entries = read_entries(root)
    entry: dict[str, Any] = {
        "seq": len(entries) + 1,
        "event": event,
        "run_id": run_id,
        "actor": actor,
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "detail": detail,
        "prev_digest": entries[-1]["digest"] if entries else "GENESIS",
    }
    entry["digest"] = hashlib.sha256(_canonical(entry)).hexdigest()
    entry["signature"] = hmac.new(key, _canonical(entry), hashlib.sha256).hexdigest()
    path = log_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def verify_log(root: Any, key: bytes) -> dict[str, Any]:
    entries = read_entries(root)
    prev = "GENESIS"
    for entry in entries:
        if entry.get("prev_digest") != prev:
            return {
                "verified": False,
                "entries": len(entries),
                "reason": f"chain broken at seq {entry.get('seq')}",
            }
        if not hmac.compare_digest(entry.get("digest", ""), hashlib.sha256(_canonical(entry)).hexdigest()):
            return {
                "verified": False,
                "entries": len(entries),
                "reason": f"digest mismatch at seq {entry.get('seq')}",
            }
        if not hmac.compare_digest(
            entry.get("signature", ""),
            hmac.new(key, _canonical(entry), hashlib.sha256).hexdigest(),
        ):
            return {
                "verified": False,
                "entries": len(entries),
                "reason": f"signature fails at seq {entry.get('seq')}",
            }
        prev = entry["digest"]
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
        checks.append(
            (
                "tampered copy fails verification",
                verify_log(root2, key)["verified"] is False,
            )
        )
        checks.append(
            (
                "wrong key fails verification",
                verify_log(root, b"wrong-key-0123456789abcdef00")["verified"] is False,
            )
        )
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
        out = verify_log(args.root, key)
        print(json.dumps(out, indent=2, sort_keys=True))
        return EXIT_OK if out["verified"] else EXIT_FAIL
    except Exception as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
