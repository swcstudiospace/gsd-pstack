#!/usr/bin/env python3
"""Signed run records (Core 40 F9).

Run records on main are hash-chained in the lifecycle bus, but a hash
chain is explicitly *not* a signature (see ``lifecycle_events.py``):
anyone can recompute it after editing a record. This module adds a
keyed signature: an HMAC-SHA256 (domain-separated with the ``record:``
prefix, so the same estate key never produces interchangeable MACs
across modules) over the canonical JSON of a run record, stored in a
sidecar ``<run_id>.sig.json`` next to the record (the record file itself
stays single-writer via ``run_record``; the sidecar is this module's
own artefact).

* ``sign_record`` writes the sidecar for a record loaded through
  ``run_record.load_run``.
* ``verify_record`` recomputes the HMAC over the record as loaded now:
  a signed record verifies; ANY tampering with the record (or the
  sidecar) fails verification. A malformed sidecar is a verification
  failure, never an exception.
* ``role_view`` projects a record for a role (with F19): the three
  views partition the record's fields, pairwise disjoint beyond the
  shared ``run_id`` identity key.

``run_id`` is validated before it ever reaches a path: no separators,
no ``..``, so a sidecar can never escape the runs dir.

The key comes from ``CORE_SIGNING_KEY`` (env) or ``--key-file``; there
is no default key -- signing without a key fails closed.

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
import errno
import hashlib
import hmac
import importlib.util
import json
import os
import re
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
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
DOMAIN = b"record:"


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
        key = Path(key_file).read_bytes().rstrip(b"\r\n")
    elif os.environ.get("CORE_SIGNING_KEY"):
        key = os.environ["CORE_SIGNING_KEY"].encode("utf-8")
    else:
        raise SigningError("no signing key: set CORE_SIGNING_KEY or pass --key-file (fail closed)")
    if len(key) < 16:
        raise SigningError("signing key too short (min 16 bytes)")
    return key


def signature_for(record: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, DOMAIN + canonical(record), hashlib.sha256).hexdigest()


def sig_path(runs_dir: Any, run_id: str) -> Path:
    if not isinstance(run_id, str) or RUN_ID_RE.fullmatch(run_id) is None or ".." in run_id:
        raise SigningError(f"run_id {run_id!r} is not a safe path component")
    return Path(runs_dir) / f"{run_id}.sig.json"


def _parent_fd(path: Path) -> tuple[int, str]:
    """Open ``path``'s parent as an anchored dir fd; return (fd, leaf).

    Every component is opened with O_NOFOLLOW against the previous
    fd, so a planted symlink -- in any intermediate component, or
    swapped in after a check -- cannot redirect access to the leaf.
    The caller closes the fd.
    """
    if not path.parts or path.parts == (".",):
        raise SigningError(f"sidecar path has no file name: {path}")
    if path.is_absolute():
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        parts = path.parts[1:]
    else:
        fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        parts = tuple(part for part in path.parts if part != ".")
    try:
        for part in parts[:-1]:
            try:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise SigningError(f"sidecar path crosses a symlink or non-directory at {part!r}: {path}") from exc
                raise
            os.close(fd)
            fd = next_fd
    except BaseException:
        os.close(fd)
        raise
    return fd, parts[-1]


def _write_sidecar(path: Path, payload: str) -> None:
    """Write ``payload`` to ``path`` without following any symlink."""
    fd, leaf_name = _parent_fd(path)
    try:
        try:
            leaf = os.open(leaf_name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644, dir_fd=fd)
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise SigningError(f"refusing to write through a symlink: {path}") from exc
            raise
        with os.fdopen(leaf, "w", encoding="utf-8") as fh:
            fh.write(payload)
    finally:
        os.close(fd)


def _read_sidecar(path: Path) -> str | None:
    """Read the sidecar through the anchored parent fd (O_NOFOLLOW);
    None when it does not exist. A symlinked sidecar is a SigningError,
    not content to verify against."""
    fd, leaf_name = _parent_fd(path)
    try:
        try:
            leaf = os.open(leaf_name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
        except FileNotFoundError:
            return None
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise SigningError(f"refusing to read through a symlink: {path}") from exc
            raise
        with os.fdopen(leaf, encoding="utf-8") as fh:
            return fh.read()
    finally:
        os.close(fd)


def sign_record(runs_dir: Any, run_id: str, key: bytes) -> dict[str, Any]:
    path = sig_path(runs_dir, run_id)  # validates run_id before any write
    record = rr.load_run(runs_dir, run_id)
    sidecar = {
        "run_id": run_id,
        "alg": "HMAC-SHA256",
        "digest": hashlib.sha256(canonical(record)).hexdigest(),
        "signature": signature_for(record, key),
    }
    _write_sidecar(path, json.dumps(sidecar, indent=2, sort_keys=True) + "\n")
    return sidecar


def verify_record(runs_dir: Any, run_id: str, key: bytes) -> dict[str, Any]:
    """Verify the sidecar against the record as it stands NOW."""
    try:
        path = sig_path(runs_dir, run_id)
    except SigningError as exc:
        return {"run_id": run_id, "verified": False, "reason": str(exc)}
    try:
        raw = _read_sidecar(path)
    except (OSError, SigningError) as exc:
        return {"run_id": run_id, "verified": False, "reason": f"sidecar unreadable: {exc}"}
    if raw is None:
        return {"run_id": run_id, "verified": False, "reason": "no signature sidecar"}
    try:
        sidecar = json.loads(raw)
    except ValueError as exc:
        return {"run_id": run_id, "verified": False, "reason": f"sidecar unreadable: {exc}"}
    if not isinstance(sidecar, dict) or not all(isinstance(sidecar.get(f), str) for f in ("digest", "signature")):
        return {"run_id": run_id, "verified": False, "reason": "sidecar malformed: digest/signature must be strings"}
    try:
        record = rr.load_run(runs_dir, run_id)
        # compare_digest raises TypeError on non-ASCII str: compare bytes.
        # A missing/corrupt record, or one whose strings cannot be
        # canonicalised (lone surrogates), is a verification FAILURE --
        # this function returns a verdict, it does not raise.
        digest_ok = hmac.compare_digest(
            sidecar["digest"].encode("utf-8", "surrogatepass"),
            hashlib.sha256(canonical(record)).hexdigest().encode("ascii"),
        )
        sig_ok = hmac.compare_digest(
            sidecar["signature"].encode("utf-8", "surrogatepass"), signature_for(record, key).encode("ascii")
        )
    except (OSError, ValueError, RecursionError) as exc:
        return {"run_id": run_id, "verified": False, "reason": f"record unreadable or uncanonicalisable: {exc}"}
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
        rr.create_run(runs, "run-f9-fixture", "core_fixture", selection={"mode": "explicit", "rationale": "fixture"})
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
        try:
            sign_record(runs, "../escape", key)
            checks.append(("traversal run_id refused", False))
        except SigningError:
            checks.append(("traversal run_id refused", True))
        sig_path(runs, "run-f9-fixture").write_text('["not", "a", "dict"]', encoding="utf-8")
        checks.append(
            ("malformed sidecar fails, never raises", verify_record(runs, "run-f9-fixture", key)["verified"] is False)
        )
        ghost = sig_path(runs, "run-ghost")
        ghost.write_text(json.dumps({"digest": "0" * 64, "signature": "0" * 64}), encoding="utf-8")
        checks.append(
            (
                "missing record fails verification, never raises",
                verify_record(runs, "run-ghost", key)["verified"] is False,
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
            # Validate run_id exactly as sign/verify do (sig_path):
            # load_run also accepts raw .json paths, and the view CLI
            # must not become a path-traversal read of arbitrary files.
            sig_path(args.runs_dir, args.run_id)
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
