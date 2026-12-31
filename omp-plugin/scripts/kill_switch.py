#!/usr/bin/env python3
"""Estate kill switch + safe mode for Core dispatch (Core 40 F40).

No kill-switch or safe-mode mechanism exists on main. This module is
the Core-scoped control, as a state file the dispatcher consults in the
same cycle it would dispatch (no polling lag):

* State: ``<root>/.gsd/_control/kill_switch.json`` --
  ``{"engaged": bool, "safe_mode": bool, "at": ..., "actor": ...,
  "reason": ...}``. Absent file = disengaged, safe mode off. Every
  flip also writes a tombstone copy beside the state; if the state
  file is deleted, the tombstone's state is what ``check_dispatch``
  enforces, so deleting the state file alone no longer releases an
  engaged switch. A state object missing the boolean ``engaged`` /
  ``safe_mode`` fields is corrupt, never "disengaged".
* FAIL CLOSED: a corrupt or non-object state file is treated as
  engaged + safe mode (dispatch refused) and reported as ``corrupt``;
  a state whose HMAC ``signature`` (written when a signing key is
  available at flip time) fails verification is likewise refused.
* ``engage`` / ``release`` flip the switch; ``safe-mode on|off`` flips
  safe mode. A flip writes the state FIRST and receipts it second, so
  a receipt never claims a flip that did not land. The receipt is
  appended to the audit log via ``audit_log.append_entry`` when a
  signing key is available (``CORE_SIGNING_KEY`` / ``--key-file``);
  if the key exists but the audit append fails, the error is raised
  to the operator -- never a silent downgrade to an unsigned
  receipt -- with the state already in its new position. Only with
  no key at all does it fall back to the local ``receipts.jsonl``,
  and that path is named in the output.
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
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
DOMAIN = b"killswitch:"

_fcntl: Any = None
try:
    import fcntl

    _fcntl = fcntl
except ImportError:  # non-Unix platform: _locked falls back to a spin lock
    pass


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
        if key_file or os.environ.get("CORE_SIGNING_KEY"):
            raise ValueError("a signing key is configured but the record_signing module is unavailable")
        return None
    if key_file:
        file_key: bytes = signing.load_key(key_file)
        return file_key
    if not os.environ.get("CORE_SIGNING_KEY"):
        return None
    env_key: bytes = signing.load_key(None)
    return env_key


def tombstone_path(root: Any) -> Path:
    return state_path(root).with_name("kill_switch.tombstone.json")


def _read_state_file(path: Path, key: bytes | None) -> dict[str, Any] | None:
    """Parse one state file; None when absent, fail-closed dict when bad."""
    if not path.is_file():
        return None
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
                "corrupt_kind": "signature",
                "reason": "signed state but no key to verify it",
            }
        if not isinstance(state["signature"], str) or not hmac.compare_digest(
            state["signature"].encode("utf-8", "surrogatepass"), _state_mac(state, key).encode("ascii")
        ):
            return {
                "engaged": True,
                "safe_mode": True,
                "corrupt": True,
                "corrupt_kind": "signature",
                "reason": "state signature fails verification",
            }
    elif key is not None:
        return {
            "engaged": True,
            "safe_mode": True,
            "corrupt": True,
            "corrupt_kind": "signature",
            "reason": "unsigned state while a signing key is configured",
        }
    if not isinstance(state.get("engaged"), bool) or not isinstance(state.get("safe_mode"), bool):
        # A hand-edited '{}' is not a disengaged switch: the boolean
        # fields the gate reads must be present and boolean.
        return {
            "engaged": True,
            "safe_mode": True,
            "corrupt": True,
            "reason": "state is missing boolean engaged/safe_mode fields",
        }
    flip = state.get("flip", 0)
    if isinstance(flip, bool) or not isinstance(flip, int):
        # F-80: a non-integer flip counter would crash the setters on
        # int(...) with a TypeError main does not catch; it is corrupt.
        return {
            "engaged": True,
            "safe_mode": True,
            "corrupt": True,
            "reason": "state flip counter is not an integer",
        }
    if flip < 0:
        # A negative counter is hand-edited state: flip counts only ever
        # increase, and a negative value would win/lose raw-state
        # comparisons unpredictably. Fail closed like the type case.
        return {
            "engaged": True,
            "safe_mode": True,
            "corrupt": True,
            "reason": "state flip counter is negative",
        }
    return state


def read_state(root: Any, key: bytes | None = None) -> dict[str, Any]:
    """Read the control state; corrupt or badly-signed state fails closed.

    If the state file itself is gone but a tombstone from the last
    flip survives, the tombstone's state is enforced: deleting the
    state file alone does not release an engaged switch.
    """
    state = _read_state_file(state_path(root), key)
    if state is not None and state.get("corrupt"):
        # A corrupt PRIMARY state fails closed as-is: a healthy
        # tombstone never whitewashes it.
        return state
    tombstone = _read_state_file(tombstone_path(root), key)
    if state is not None:
        if (
            tombstone is not None
            and not tombstone.get("corrupt")
            and isinstance(tombstone.get("flip"), int)
            and isinstance(state.get("flip"), int)
            and tombstone["flip"] > state["flip"]
        ):
            # Both files present and healthy: the higher flip counter
            # is the current intent (a crash between the two publishes,
            # or a replayed older state file, must not roll the switch
            # back).
            tombstone["recovered_from_tombstone"] = True
            return tombstone
        return state
    if tombstone is not None:
        tombstone["recovered_from_tombstone"] = True
        return tombstone
    return {"engaged": False, "safe_mode": False}


def _read_raw_state(root: Any) -> dict[str, Any] | None:
    """The state file's parsed dict with NO signature judgement.

    Only the re-anchor path uses this: when the state is corrupt
    solely because its signature cannot be verified under the
    current key (rotation, key added/removed), an operator may
    deliberately re-anchor -- adopt the raw state, flip it, and
    re-sign under the current key.
    """
    candidates: list[dict[str, Any]] = []
    for path in (state_path(root), tombstone_path(root)):
        if not path.is_file():
            continue
        try:
            state: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # F-81: only adopt a raw state that carries the boolean fields
        # the gate reads; a fieldless dict is not an adoptable state.
        if (
            isinstance(state, dict)
            and isinstance(state.get("engaged"), bool)
            and isinstance(state.get("safe_mode"), bool)
        ):
            candidates.append(state)
    if not candidates:
        return None

    # F-81: the higher flip counter is the newer intent -- a replayed
    # older primary must not roll back a newer tombstone.
    def _flip_of(st: dict[str, Any]) -> int:
        flip = st.get("flip", 0)
        return flip if isinstance(flip, int) and not isinstance(flip, bool) else -1

    return max(candidates, key=_flip_of)


def _write_state(root: Any, state: dict[str, Any], key: bytes | None) -> dict[str, Any]:
    if key is not None:
        state["signature"] = _state_mac(state, key)
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, indent=2, sort_keys=True) + "\n"
    # Tombstone first, then the state: whichever publish a crash
    # interrupts, read_state resolves to the higher flip counter.
    # mkstemp names are random and O_EXCL -- never a predictable
    # path a planted symlink can ride.
    for target in (tombstone_path(root), path):
        fd, tmp = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, target)  # atomic: readers never see a truncated state
            if hasattr(os, "O_DIRECTORY"):
                # POSIX only: fsync the directory so the rename itself
                # is durable, not just the bytes. Best-effort elsewhere.
                try:
                    dir_fd = os.open(str(target.parent), os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(dir_fd)
                    finally:
                        os.close(dir_fd)
                except OSError:
                    pass
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return state


@contextmanager
def _locked(root: Any) -> Iterator[None]:
    lock_dir = state_path(root).parent
    lock_dir.mkdir(parents=True, exist_ok=True)
    if _fcntl is not None:
        with (lock_dir / "kill_switch.lock").open("a+") as fh:
            _fcntl.flock(fh, _fcntl.LOCK_EX)
            try:
                yield
            finally:
                _fcntl.flock(fh, _fcntl.LOCK_UN)
        return
    # Fallback for platforms without fcntl (e.g. Windows): an O_EXCL
    # spin lock carrying a holder token. The holder unlinks only its
    # OWN lock, and a lock left by a crashed holder (mtime older than
    # the stale bound) may be broken by a waiter -- the flock path
    # gets both properties from the kernel; here they are explicit.
    lock_file = lock_dir / "kill_switch.lockfile"
    token = f"{os.getpid()}:{time.time_ns()}"
    fd: int | None = None
    stale_seen: tuple[int, int] | None = None
    for _ in range(200):
        try:
            fd = os.open(lock_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            break
        except FileExistsError:
            try:
                st = lock_file.stat()
                identity = (st.st_ino, st.st_mtime_ns)
                if time.time() - st.st_mtime > 30 and stale_seen == identity:
                    # The SAME stale file observed twice: break it by
                    # RENAMING it aside (atomic -- exactly one waiter
                    # wins the rename) and unlinking the renamed copy.
                    # The lock PATH is never unlinked, so a fresh lock
                    # another waiter creates there cannot be removed.
                    stale_name = lock_dir / f".stale-{os.getpid()}-{st.st_ino}"
                    try:
                        os.rename(lock_file, stale_name)
                        moved = stale_name.stat()
                        if (moved.st_ino, moved.st_mtime_ns) != identity:
                            # F-79: the rename moved a FRESH lock another
                            # waiter created after our observation, not the
                            # stale file we saw. Put it back untouched --
                            # unlinking it would admit two holders.
                            os.rename(stale_name, lock_file)
                        else:
                            stale_name.unlink()
                    except OSError:
                        pass
                    stale_seen = None
                    continue
                stale_seen = identity
            except OSError:
                stale_seen = None
            time.sleep(0.05)
    if fd is None:
        raise OSError(f"could not acquire the kill-switch lock: {lock_file}")
    try:
        os.write(fd, token.encode("utf-8"))
        yield
    finally:
        os.close(fd)
        try:
            if lock_file.read_text(encoding="utf-8") == token:
                lock_file.unlink()
        except OSError:
            pass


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


def set_switch(
    root: Any, *, engaged: bool, actor: str, reason: str = "", key_file: Any = None, reanchor: bool = False
) -> dict[str, Any]:
    with _locked(root):
        return _set_switch_locked(
            root, engaged=engaged, actor=actor, reason=reason, key_file=key_file, reanchor=reanchor
        )


def _set_switch_locked(
    root: Any, *, engaged: bool, actor: str, reason: str = "", key_file: Any = None, reanchor: bool = False
) -> dict[str, Any]:
    key = _try_key(key_file)
    state = read_state(root, key)
    if state.get("corrupt"):
        if reanchor and state.get("corrupt_kind") == "signature":
            raw = _read_raw_state(root)
            if raw is not None:
                state = raw
            else:
                raise ValueError(f"control state is corrupt ({state.get('reason')}); refusing to flip over it")
        else:
            raise ValueError(f"control state is corrupt ({state.get('reason')}); refusing to flip over it")
    state.pop("signature", None)
    state.pop("recovered_from_tombstone", None)
    state["flip"] = int(state.get("flip", 0)) + 1
    state.update(
        {
            "engaged": engaged,
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "actor": actor,
            "reason": reason,
        }
    )
    # State first, receipt second: a receipt must never claim a flip
    # that did not land. A receipt failure is reported IN the result
    # (receipt_error) with the flip state itself, so the operator can
    # always tell the flip landed -- never an ambiguous error.
    _write_state(root, state, key)
    try:
        receipt = _receipt(root, "killswitch.engaged" if engaged else "killswitch.released", actor, key, key_file)
    except Exception as exc:  # reported in the result, never hidden
        return {**state, "receipt": None, "receipt_error": f"flip landed but the receipt failed: {exc}"}
    return {**state, "receipt": receipt}


def set_safe_mode(root: Any, *, on: bool, actor: str, key_file: Any = None, reanchor: bool = False) -> dict[str, Any]:
    with _locked(root):
        return _set_safe_mode_locked(root, on=on, actor=actor, key_file=key_file, reanchor=reanchor)


def _set_safe_mode_locked(
    root: Any, *, on: bool, actor: str, key_file: Any = None, reanchor: bool = False
) -> dict[str, Any]:
    key = _try_key(key_file)
    state = read_state(root, key)
    if state.get("corrupt"):
        if reanchor and state.get("corrupt_kind") == "signature":
            raw = _read_raw_state(root)
            if raw is not None:
                state = raw
            else:
                raise ValueError(f"control state is corrupt ({state.get('reason')}); refusing to flip over it")
        else:
            raise ValueError(f"control state is corrupt ({state.get('reason')}); refusing to flip over it")
    state.pop("signature", None)
    state.pop("recovered_from_tombstone", None)
    state["flip"] = int(state.get("flip", 0)) + 1
    state.update({"safe_mode": on, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "actor": actor})
    _write_state(root, state, key)
    try:
        receipt = _receipt(root, "safemode.on" if on else "safemode.off", actor, key, key_file)
    except Exception as exc:  # reported in the result, never hidden
        return {**state, "receipt": None, "receipt_error": f"flip landed but the receipt failed: {exc}"}
    return {**state, "receipt": receipt}


def check_dispatch(root: Any, *, dry_run: bool = False, key_file: Any = None) -> dict[str, Any]:
    try:
        key = _try_key(key_file)
    except Exception as exc:
        # The pre-dispatch gate fails closed AS DATA: a key that cannot
        # be loaded is a refusal result, never an exception escaping
        # into the dispatcher. Broad catch on purpose (F-82): loading
        # the record_signing sibling can raise ImportError/SyntaxError
        # from exec_module, not only OSError/ValueError.
        return {"allowed": False, "reason": f"signing key could not be loaded; failing closed: {exc}", "state": {}}
    state = read_state(root, key)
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
        state_path(root).write_text("{}", encoding="utf-8")
        checks.append(("field-less state is corrupt, not disengaged", not check_dispatch(root)["allowed"]))
        try:
            set_switch(root, engaged=False, actor="self-test")
            checks.append(("flip over corrupt state refused", False))
        except ValueError:
            checks.append(("flip over corrupt state refused", True))
        state_path(root).unlink()
        tombstone_path(root).unlink(missing_ok=True)
        set_switch(root, engaged=True, actor="self-test")
        state_path(root).unlink()
        checks.append(("deleted state file: tombstone keeps the switch engaged", not check_dispatch(root)["allowed"]))
        set_switch(root, engaged=False, actor="self-test")
        state_path(root).unlink()
        checks.append(("deleted state file after release: tombstone allows dispatch", check_dispatch(root)["allowed"]))
        st = read_state(root)
        # (The counter restarted when the corrupt-state section above
        # deleted both files: engage + release since then == 2.)
        checks.append(("flip counter recorded", isinstance(st.get("flip"), int) and st["flip"] == 2))
        # Key-mismatch lockout has a deliberate recovery: --reanchor.
        raw = json.loads(state_path(root).read_text(encoding="utf-8")) if state_path(root).is_file() else None
        if raw is None:
            raw = json.loads(tombstone_path(root).read_text(encoding="utf-8"))
        raw["signature"] = "0" * 64
        state_path(root).write_text(json.dumps(raw), encoding="utf-8")
        try:
            set_switch(root, engaged=True, actor="self-test")
            checks.append(("flip over badly-signed state refused without reanchor", False))
        except ValueError:
            checks.append(("flip over badly-signed state refused without reanchor", True))
        try:
            set_switch(root, engaged=True, actor="self-test", reanchor=True)
            checks.append(("reanchor flips and re-signs under the current key", not check_dispatch(root)["allowed"]))
        except ValueError:
            checks.append(("reanchor flips and re-signs under the current key", False))
        # Re-anchor also works when ONLY the tombstone survives and it
        # is the badly-signed copy (primary deleted).
        root_t = root.parent / "reanchor-tombstone"
        set_switch(root_t, engaged=True, actor="self-test")
        state_path(root_t).unlink()
        raw_t = json.loads(tombstone_path(root_t).read_text(encoding="utf-8"))
        raw_t["signature"] = "0" * 64
        tombstone_path(root_t).write_text(json.dumps(raw_t), encoding="utf-8")
        try:
            flipped_t = set_switch(root_t, engaged=False, actor="self-test", reanchor=True)
            checks.append(("tombstone-only reanchor flips", flipped_t["engaged"] is False))
        except ValueError:
            checks.append(("tombstone-only reanchor flips", False))
        set_switch(root, engaged=False, actor="self-test")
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
        if name in ("engage", "release", "safe-mode"):
            p.add_argument("--reanchor", action="store_true")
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
                args.root,
                engaged=True,
                actor=args.actor,
                reason=args.reason,
                key_file=args.key_file,
                reanchor=args.reanchor,
            )
        elif args.cmd == "release":
            out = set_switch(args.root, engaged=False, actor=args.actor, key_file=args.key_file, reanchor=args.reanchor)
        elif args.cmd == "safe-mode":
            if args.on == args.off:
                print(json.dumps({"status": "usage_error", "error": "pass exactly one of --on/--off"}), file=sys.stderr)
                return EXIT_USAGE
            out = set_safe_mode(args.root, on=args.on, actor=args.actor, key_file=args.key_file, reanchor=args.reanchor)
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
    if out.get("receipt_error"):
        # F-75: the flip landed but its receipt failed -- that must be
        # distinguishable by exit code, not only by a field in the JSON.
        return EXIT_REFUSED
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
