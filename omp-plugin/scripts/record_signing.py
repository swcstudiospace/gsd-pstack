#!/usr/bin/env python3
"""Signed run records (Core 40 F9).

Run records on main are hash-chained in the lifecycle bus, but a hash
chain is explicitly *not* a signature (see ``lifecycle_events.py``):
anyone can recompute it after editing a record.  This module adds a
keyed signature: an HMAC-SHA256 over the canonical JSON of a run record,
stored in a sidecar ``<run_id>.sig.json`` next to the record (the record
file itself stays single-writer via ``run_record``; the sidecar is this
module's own artefact).

* ``sign_record`` writes the sidecar for a record loaded through
  ``run_record.load_run``.
* ``verify_record`` recomputes the HMAC over the record as loaded now:
  a signed record verifies; ANY tampering with the record (or the
  sidecar) fails verification.
* ``role_view`` projects a record for a role (with F19): ``operator``
  sees operational fields, ``auditor`` sees verdicts + digests,
  ``public`` sees identity + state only.  The three views are pairwise
  disjoint in field sets beyond the shared identity keys.

The key comes from ``CORE_SIGNING_KEY`` (env) or ``--key-file``; there is
no default key -- signing without a key fails closed.

CLI::

    record_signing.py sign --runs-dir D --run-id ID [--key-file F]
    record_signing.py verify --runs-dir D --run-id ID [--key-file F]
    record_signing.py view --runs-dir D --run-id ID --role ROLE
    record_signing.py --self-test

Exit codes: 0 ok / verified, 1 verification failure or refusal, 2 usage.
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2

ROLE_VIEWS: dict[str, tuple[str, ...]] = {
    "operator": ("run_id", "state", "selection", "updated_at"),
    "auditor": ("run_id", "verdicts", "created_at"),
    "public": ("run_id", "tool"),
}
SHARED_KEYS = frozenset({"run_id"})


def _load_sibling(name: str) -> Any:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"record_signing_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load sibling module: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


rr = _load_sibling("run_record")


class SigningError(ValueError):
    """Signing or verification input violates the contract."""


def canonical(record: dict[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def load_key(key_file: Any = None) -> bytes:
    if key_file:
        key = Path(key_file).read_bytes().strip()
    elif os.environ.get("CORE_SIGNING_KEY"):
        key = os.environ["CORE_SIGNING_KEY"].encode("utf-8")
    else:
        raise SigningError("no signing key: set CORE_SIGNING_KEY or pass --key-file (fail closed)")
    if len(key) < 16:
        raise SigningError("signing key too short (min 16 bytes)")
    return key


def signature_for(record: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, canonical(record), hashlib.sha256).hexdigest()


def sig_path(runs_dir: Any, run_id: str) -> Path:
    return Path(runs_dir) / f"{run_id}.sig.json"


def sign_record(runs_dir: Any, run_id: str, key: bytes) -> dict[str, Any]:
    record = rr.load_run(runs_dir, run_id)
    sidecar = {
        "run_id": run_id,
        "alg": "HMAC-SHA256",
        "digest": hashlib.sha256(canonical(record)).hexdigest(),
        "signature": signature_for(record, key),
    }
    sig_path(runs_dir, run_id).write_text(json.dumps(sidecar, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return sidecar


def verify_record(runs_dir: Any, run_id: str, key: bytes) -> dict[str, Any]:
    """Verify the sidecar against the record as it stands NOW."""
    path = sig_path(runs_dir, run_id)
    if not path.is_file():
        return {"run_id": run_id, "verified": False, "reason": "no signature sidecar"}
    try:
        sidecar = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "run_id": run_id,
            "verified": False,
            "reason": f"sidecar unreadable: {exc}",
        }
    record = rr.load_run(runs_dir, run_id)
    digest_ok = hmac.compare_digest(sidecar.get("digest", ""), hashlib.sha256(canonical(record)).hexdigest())
    sig_ok = hmac.compare_digest(sidecar.get("signature", ""), signature_for(record, key))
    return {
        "run_id": run_id,
        "verified": bool(digest_ok and sig_ok),
        "digest_ok": digest_ok,
        "signature_ok": sig_ok,
        "reason": "ok" if (digest_ok and sig_ok) else "record or sidecar tampered, or wrong key",
    }


def role_view(record: dict[str, Any], role: str) -> dict[str, Any]:
    if role not in ROLE_VIEWS:
        raise SigningError(f"unknown role {role!r}; roles: {sorted(ROLE_VIEWS)}")
    return {k: record[k] for k in ROLE_VIEWS[role] if k in record}


def views_disjoint() -> bool:
    sets = {role: set(fields) - SHARED_KEYS for role, fields in ROLE_VIEWS.items()}
    roles = sorted(sets)
    return all(not (sets[a] & sets[b]) for i, a in enumerate(roles) for b in roles[i + 1 :])


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    key = b"self-test-key-0123456789abcdef"
    with tempfile.TemporaryDirectory() as td:
        runs = Path(td) / "runs"
        rr.create_run(
            runs,
            "run-f9-fixture",
            "core_fixture",
            selection={"mode": "explicit", "rationale": "fixture"},
        )
        sidecar = sign_record(runs, "run-f9-fixture", key)
        checks.append(("sign writes sidecar", sidecar["alg"] == "HMAC-SHA256"))
        out = verify_record(runs, "run-f9-fixture", key)
        checks.append(("signed record verifies", out["verified"] is True))
        rec = rr.load_run(runs, "run-f9-fixture")
        rec["selection"] = {"mode": "explicit", "rationale": "tampered"}
        rr.save_run(rec, runs)
        out = verify_record(runs, "run-f9-fixture", key)
        checks.append(("tampered copy fails verification", out["verified"] is False))
        out = verify_record(runs, "run-f9-fixture", b"wrong-key-0123456789abcdef00")
        checks.append(("wrong key fails verification", out["verified"] is False))
        rec = rr.load_run(runs, "run-f9-fixture")
        views = {role: role_view(rec, role) for role in ROLE_VIEWS}
        checks.append(("role views pairwise disjoint beyond run_id", views_disjoint()))
        checks.append(
            (
                "public view hides verdicts/selection",
                "verdicts" not in views["public"] and "selection" not in views["public"],
            )
        )
        saved = os.environ.pop("CORE_SIGNING_KEY", None)
        try:
            load_key(None)
            checks.append(("no key fails closed", False))
        except SigningError:
            checks.append(("no key fails closed", True))
        finally:
            if saved is not None:
                os.environ["CORE_SIGNING_KEY"] = saved
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_FAIL


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("sign", "verify", "view"):
        p = sub.add_parser(name)
        p.add_argument("--runs-dir", required=True)
        p.add_argument("--run-id", required=True)
        p.add_argument("--key-file")
        if name == "view":
            p.add_argument("--role", required=True)
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.cmd:
        ap.print_usage()
        return EXIT_USAGE
    try:
        if args.cmd == "view":
            out: Any = role_view(rr.load_run(args.runs_dir, args.run_id), args.role)
            print(json.dumps(out, indent=2, sort_keys=True))
            return EXIT_OK
        key = load_key(args.key_file)
        if args.cmd == "sign":
            out = sign_record(args.runs_dir, args.run_id, key)
            print(json.dumps(out, indent=2, sort_keys=True))
            return EXIT_OK
        out = verify_record(args.runs_dir, args.run_id, key)
        print(json.dumps(out, indent=2, sort_keys=True))
        return EXIT_OK if out["verified"] else EXIT_FAIL
    except Exception as exc:
        print(json.dumps({"status": "refused", "error": str(exc)}), file=sys.stderr)
        return EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
