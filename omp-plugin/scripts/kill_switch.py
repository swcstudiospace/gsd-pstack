#!/usr/bin/env python3
"""Estate kill switch + safe mode for Core dispatch (Core 40 F40).

No kill-switch or safe-mode mechanism exists on main. This module is
the Core-scoped control, as a state file the dispatcher consults in the
same cycle it would dispatch (no polling lag):

* State: ``<root>/.gsd/_control/kill_switch.json`` --
  ``{"engaged": bool, "safe_mode": bool, "at": ..., "actor": ...,
  "reason": ...}``. Absent file = disengaged, safe mode off.
* FAIL CLOSED: a corrupt or non-object state file is treated as
  engaged + safe mode (dispatch refused) and reported as ``corrupt``;
  a state whose HMAC ``signature`` (written when a signing key is
  available at flip time) fails verification is likewise refused.
* ``engage`` / ``release`` flip the switch; ``safe-mode on|off`` flips
  safe mode. The flip is receipted BEFORE it is reported: appended to
  the audit log via ``audit_log.append_entry`` when a signing key is
  available (``CORE_SIGNING_KEY`` / ``--key-file``); if the key exists
  but the audit append fails, the flip FAILS -- it never silently
  downgrades to an unsigned receipt. Only with no key at all does it
  fall back to the local ``receipts.jsonl``, and that path is named in
  the output.
* ``check_dispatch(dry_run=...)`` is the pre-dispatch gate: switch
  engaged -> refuse (any dispatch); safe mode on and the dispatch is
  not a dry run -> refuse; otherwise allow. The check is a single file
  read, so an engaged switch halts dispatch within one cycle.

Trust model: ``actor`` is caller-asserted (as across Core's tooling);
the signed audit receipt is what makes a flip attributable after the
fact, and a keyed state signature makes silent state edits fail
closed at the next check.

CLI::

    kill_switch.py engage --root R --actor A [--reason TEXT] [--key-file F]
    kill_switch.py release --root R --actor A [--key-file F]
    kill_switch.py safe-mode --root R --actor A --on|--off [--key-file F]
    kill_switch.py check --root R [--dry-run]
    kill_switch.py status --root R
    kill_switch.py --self-test

Exit codes: 0 allowed / done, 1 dispatch refused, 2 usage.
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
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
DOMAIN = b"killswitch:"


def _load_sibling(name: str) -> Any:
    path = Path(__file__).resolve().parent / f"{name}.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"kill_switch_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load sibling module: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def state_path(root: Any) -> Path:
    return Path(root) / ".gsd" / "_control" / "kill_switch.json"


def _state_mac(state: dict[str, Any], key: bytes) -> str:
    body = {k: v for k, v in state.items() if k != "signature"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(key, DOMAIN + canonical, hashlib.sha256).hexdigest()


def _try_key(key_file: Any = None) -> bytes | None:
    """Return the configured key, or None when NO key is configured.

    An explicitly supplied --key-file that cannot be loaded is an
    error, never a silent downgrade to unsigned operation.
    """
    signing = _load_sibling("record_signing")
    if signing is None:
        if key_file:
            raise ValueError("--key-file given but record_signing module unavailable")
        return None
    if key_file:
        file_key: bytes = signing.load_key(key_file)
        return file_key
    if not os.environ.get("CORE_SIGNING_KEY"):
        return None
    env_key: bytes = signing.load_key(None)
    return env_key


def read_state(root: Any, key: bytes | None = None) -> dict[str, Any]:
    """Read the control state; corrupt or badly-signed state fails closed."""
    path = state_path(root)
    if not path.is_file():
        return {"engaged": False, "safe_mode": False}
    try:
        text = path.read_text(encoding="utf-8")
        state: Any = json.loads(text)
    except (OSError, ValueError):
        return {"engaged": True, "safe_mode": True, "corrupt": True, "reason": "state file unreadable"}
    if not isinstance(state, dict):
        return {"engaged": True, "safe_mode": True, "corrupt": True, "reason": "state file is not an object"}
    if "signature" in state:
        if key is None:
            return {
                "engaged": True,
                "safe_mode": True,
                "corrupt": True,
                "reason": "signed state but no key to verify it",
            }
        if not isinstance(state["signature"], str) or not hmac.compare_digest(
            state["signature"].encode("utf-8", "surrogatepass"), _state_mac(state, key).encode("ascii")
        ):
            return {"engaged": True, "safe_mode": True, "corrupt": True, "reason": "state signature fails verification"}
    elif key is not None:
        return {
            "engaged": True,
            "safe_mode": True,
            "corrupt": True,
            "reason": "unsigned state while a signing key is configured",
        }
    return state


def _write_state(root: Any, state: dict[str, Any], key: bytes | None) -> dict[str, Any]:
    if key is not None:
        state["signature"] = _state_mac(state, key)
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)  # atomic: readers never see a truncated state
    return state


@contextmanager
def _locked(root: Any) -> Iterator[None]:
    import fcntl

    lock_path = state_path(root).parent / "kill_switch.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _receipt(root: Any, event: str, actor: str, key: bytes | None, key_file: Any = None) -> str:
    """Receipt a control flip. Keyed flips MUST reach the audit log."""
    audit = _load_sibling("audit_log")
    if key is not None:
        if audit is None:
            raise ValueError("signing key present but audit_log module unavailable; flip not receipted, refusing")
        audit.append_entry(root, event, "kill-switch", actor, key)
        return "audit_log"
    path = Path(root) / ".gsd" / "_control" / "receipts.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"event": event, "actor": actor, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")
    return "local_receipts"


def set_switch(root: Any, *, engaged: bool, actor: str, reason: str = "", key_file: Any = None) -> dict[str, Any]:
    with _locked(root):
        return _set_switch_locked(root, engaged=engaged, actor=actor, reason=reason, key_file=key_file)


def _set_switch_locked(
    root: Any, *, engaged: bool, actor: str, reason: str = "", key_file: Any = None
) -> dict[str, Any]:
    key = _try_key(key_file)
    state = read_state(root, key)
    if state.get("corrupt"):
        raise ValueError(f"control state is corrupt ({state.get('reason')}); refusing to flip over it")
    state.pop("signature", None)
    state.update(
        {
            "engaged": engaged,
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "actor": actor,
            "reason": reason,
        }
    )
    receipt = _receipt(root, "killswitch.engaged" if engaged else "killswitch.released", actor, key, key_file)
    _write_state(root, state, key)
    return {**state, "receipt": receipt}


def set_safe_mode(root: Any, *, on: bool, actor: str, key_file: Any = None) -> dict[str, Any]:
    with _locked(root):
        return _set_safe_mode_locked(root, on=on, actor=actor, key_file=key_file)


def _set_safe_mode_locked(root: Any, *, on: bool, actor: str, key_file: Any = None) -> dict[str, Any]:
    key = _try_key(key_file)
    state = read_state(root, key)
    if state.get("corrupt"):
        raise ValueError(f"control state is corrupt ({state.get('reason')}); refusing to flip over it")
    state.pop("signature", None)
    state.update({"safe_mode": on, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "actor": actor})
    receipt = _receipt(root, "safemode.on" if on else "safemode.off", actor, key, key_file)
    _write_state(root, state, key)
    return {**state, "receipt": receipt}


def check_dispatch(root: Any, *, dry_run: bool = False, key_file: Any = None) -> dict[str, Any]:
    state = read_state(root, _try_key(key_file))
    if state.get("corrupt"):
        return {"allowed": False, "reason": f"control state corrupt: {state.get('reason')}", "state": state}
    if state.get("engaged"):
        return {"allowed": False, "reason": "kill switch engaged", "state": state}
    if state.get("safe_mode") and not dry_run:
        return {"allowed": False, "reason": "safe mode: non-dry-run dispatch refused", "state": state}
    return {"allowed": True, "reason": "ok", "state": state}


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        checks.append(("default state allows dispatch", check_dispatch(root)["allowed"]))
        out = set_switch(root, engaged=True, actor="self-test", reason="fixture load")
        checks.append(("engage receipts the flip", out["receipt"] in ("audit_log", "local_receipts")))
        checks.append(("engaged switch refuses dispatch", not check_dispatch(root)["allowed"]))
        checks.append(("engaged switch refuses even dry runs", not check_dispatch(root, dry_run=True)["allowed"]))
        set_switch(root, engaged=False, actor="self-test")
        checks.append(("release restores dispatch", check_dispatch(root)["allowed"]))
        set_safe_mode(root, on=True, actor="self-test")
        checks.append(("safe mode refuses non-dry-run", not check_dispatch(root)["allowed"]))
        checks.append(("safe mode allows dry runs", check_dispatch(root, dry_run=True)["allowed"]))
        set_safe_mode(root, on=False, actor="self-test")
        checks.append(("safe mode off restores dispatch", check_dispatch(root)["allowed"]))
        receipts_path = root / ".gsd" / "_control" / "receipts.jsonl"
        receipts = receipts_path.read_text(encoding="utf-8") if receipts_path.is_file() else ""
        checks.append(
            (
                "flips receipted (audit path or local receipts)",
                "killswitch.engaged" in receipts or out["receipt"] == "audit_log",
            )
        )
        state_path(root).write_text("{corrupt", encoding="utf-8")
        checks.append(("corrupt state fails closed", not check_dispatch(root)["allowed"]))
        state_path(root).write_text('["not", "an", "object"]', encoding="utf-8")
        checks.append(("non-object state fails closed", not check_dispatch(root)["allowed"]))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_REFUSED


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("engage", "release", "safe-mode", "check", "status"):
        p = sub.add_parser(name)
        p.add_argument("--root", default=".")
        p.add_argument("--actor", default="operator")
        p.add_argument("--key-file")
        if name == "engage":
            p.add_argument("--reason", default="")
        if name == "safe-mode":
            p.add_argument("--on", action="store_true")
            p.add_argument("--off", action="store_true")
        if name == "check":
            p.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.cmd:
        ap.print_usage()
        return EXIT_USAGE
    try:
        if args.cmd == "engage":
            out: dict[str, Any] = set_switch(
                args.root, engaged=True, actor=args.actor, reason=args.reason, key_file=args.key_file
            )
        elif args.cmd == "release":
            out = set_switch(args.root, engaged=False, actor=args.actor, key_file=args.key_file)
        elif args.cmd == "safe-mode":
            if args.on == args.off:
                print(json.dumps({"status": "usage_error", "error": "pass exactly one of --on/--off"}), file=sys.stderr)
                return EXIT_USAGE
            out = set_safe_mode(args.root, on=args.on, actor=args.actor, key_file=args.key_file)
        elif args.cmd == "status":
            out = read_state(args.root, _try_key(args.key_file))
        else:
            out = check_dispatch(args.root, dry_run=args.dry_run, key_file=args.key_file)
            print(json.dumps(out, indent=2, sort_keys=True))
            return EXIT_OK if out["allowed"] else EXIT_REFUSED
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "usage_error", "error": str(exc)}), file=sys.stderr)
        return EXIT_USAGE
    print(json.dumps(out, indent=2, sort_keys=True))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
