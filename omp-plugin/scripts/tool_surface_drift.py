#!/usr/bin/env python3
"""Tool-surface drift detection, pre-dispatch (Core 40 F37).

``harness_drift.py`` diffs the pstack source tree against its harness
mirror -- it is not a tool-surface check and nothing gates dispatch on
it. This module pins the TOOL SURFACE: each registry tool's name plus a
POSITIONAL fingerprint dict ``{kind, suite_entry, ref, type}`` (a dict,
not a sorted list, so swapping two fields' values is drift, not a
match). For ``code`` entry points whose ref resolves to a file, the
fingerprint also carries ``ref_sha256`` -- the hash of the tool's
implementation -- so editing a tool's code without touching the
registry is drift too. A malformed registry entry (non-object, no
name, missing fields) fails the surface computation loudly; entries
are never silently skipped. ``check`` recomputes the live surface
pre-dispatch:

* No drift -> exit 0, dispatch may proceed.
* Drift -> exit 1 and a DRIFT FLAG record is written
  (``<root>/.gsd/_drift/flags.jsonl``, append-only) naming the
  added/removed/changed tools. With ``--hitl-root`` the flag is also
  raised as a HITL question; a failed raise is recorded in the flag
  record, never propagated over the flag itself.
* No snapshot pinned -> exit 1 (dispatch held, flag written with
  ``unpinned``), NOT a usage error: a dispatcher must be able to tell
  "pin a snapshot" from "bad arguments" by exit code alone.

Trust anchor: the snapshot is operator-pinned state. ``snapshot``
REFUSES to overwrite an existing snapshot unless ``--force`` is given
(the publish is an atomic no-clobber link, so the refusal holds under
concurrency), so re-pinning is always a deliberate act; every pin is
receipted to ``receipts.jsonl`` beside the snapshot with its actor.
The snapshot carries the surface digest so a hand-edited snapshot
that no longer matches its own digest is rejected by ``check``; when
a signing key is configured (``CORE_SIGNING_KEY`` / ``--key-file``,
the same key discipline as the kill switch) the snapshot also carries
an HMAC signature over the digest, and ``check`` refuses a snapshot
that is unsigned-while-keyed, signed-without-a-key, or badly signed.

The surface comes from ``tool_registry.py``'s registry, or from a
surface JSON file (``--surface FILE``: ``{tool: [args...]}``) which is
how fixtures exercise it.

CLI::

    tool_surface_drift.py snapshot [--surface FILE] [--snapshot FILE] [--force]
    tool_surface_drift.py check [--surface FILE] [--snapshot FILE] [--root R] [--hitl-root R]
    tool_surface_drift.py --self-test

Exit codes: 0 no drift / snapshot written, 1 drift flagged, 2 usage.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_DRIFT, EXIT_USAGE = 0, 1, 2
DEFAULT_SNAPSHOT = ".gsd/_drift/surface-snapshot.json"
DOMAIN = b"toolsurface:"


def _try_key(key_file: Any = None) -> bytes | None:
    """Return the configured signing key, or None when none is configured.

    Mirrors kill_switch._try_key: an explicitly supplied --key-file
    that cannot be loaded is an error, never a silent downgrade.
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


def _snapshot_mac(digest: str, key: bytes) -> str:
    return hmac.new(key, DOMAIN + digest.encode("utf-8"), hashlib.sha256).hexdigest()


def _load_sibling(name: str) -> Any:
    path = Path(__file__).resolve().parent / f"{name}.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"tool_surface_drift_{name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load sibling module: {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def surface_digest(surface: dict[str, Any]) -> str:
    # No default=str: non-JSON-native values are an error, never a
    # stringified collision between distinct surfaces.
    canonical = json.dumps(surface, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def live_surface(surface_file: Any = None) -> dict[str, Any]:
    if surface_file:
        raw = json.loads(Path(surface_file).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("surface file must be a JSON object")
        return {str(k): v for k, v in raw.items()}
    registry = _load_sibling("tool_registry")
    if registry is None:
        raise ValueError("no --surface file and tool_registry.py not found beside this module")
    data = registry.load_registry(registry.default_registry_path(Path.cwd()))
    if not isinstance(data, dict) or not isinstance(data.get("tools"), list):
        raise ValueError("registry did not yield an object with a tools list")
    surface: dict[str, Any] = {}
    for tool in data.get("tools", []):
        # Malformed entries fail loudly: a silently skipped or
        # default-filled tool would shrink the pinned surface and let
        # drift hide inside the gap.
        if not isinstance(tool, dict) or not tool.get("name"):
            raise ValueError(f"registry tool entry is malformed (not an object with a name): {tool!r}")
        if "kind" not in tool or "suite_entry" not in tool:
            raise ValueError(f"registry tool {tool['name']!r} is missing kind/suite_entry")
        entry_point = tool.get("entry_point")
        if isinstance(entry_point, dict):
            if "ref" not in entry_point or "type" not in entry_point:
                raise ValueError(f"registry tool {tool['name']!r} entry_point is missing ref/type")
            ref, ep_type = str(entry_point["ref"]), str(entry_point["type"])
        elif isinstance(entry_point, str):
            ref, ep_type = entry_point, ""
        elif entry_point is None:
            ref, ep_type = "", ""
        else:
            raise ValueError(f"registry tool {tool['name']!r} has a malformed entry_point: {entry_point!r}")
        fingerprint: dict[str, Any] = {
            "kind": str(tool["kind"]),
            "suite_entry": str(tool["suite_entry"]),
            "ref": ref,
            "type": ep_type,
        }
        if str(tool["name"]) in surface:
            raise ValueError(f"registry lists tool {tool['name']!r} twice; refusing to collapse the entries")
        if ep_type == "code":
            # Bind the implementation's contents, not just its path:
            # editing the tool's code is drift even when the registry
            # record is untouched. A file present at pin time but gone
            # at check time loses the field -- which is itself drift.
            # The ref must stay INSIDE the repo root: a traversal or
            # absolute ref is a malformed registry, never a file to
            # read and hash from outside the tree.
            root = Path.cwd().resolve()
            target = (root / ref.split("#", 1)[0]).resolve()
            if target != root and root not in target.parents:
                raise ValueError(f"registry tool {tool['name']!r} code ref escapes the repo root: {ref!r}")
            if target.is_file():
                fingerprint["ref_sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
        surface[str(tool["name"])] = fingerprint
    if not surface:
        raise ValueError("registry yielded an empty tool surface")
    return surface


def diff_surfaces(pinned: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    added = sorted(set(live) - set(pinned))
    removed = sorted(set(pinned) - set(live))
    changed = sorted(k for k in set(pinned) & set(live) if pinned[k] != live[k])
    return {"drift": bool(added or removed or changed), "added": added, "removed": removed, "changed_args": changed}


def write_snapshot(
    surface: dict[str, Any],
    snapshot_file: Any,
    *,
    force: bool = False,
    key: bytes | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    path = Path(snapshot_file)
    if path.is_file() and not force:
        raise ValueError(f"snapshot already exists at {path}; re-pinning requires --force (deliberate act)")
    snap: dict[str, Any] = {"digest": surface_digest(surface), "surface": surface}
    if key is not None:
        snap["signature"] = _snapshot_mac(snap["digest"], key)
    path.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp: random, O_EXCL -- never a predictable temp path a
    # planted symlink can ride.
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(snap, indent=2, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        if force:
            os.replace(tmp, path)  # atomic: a crash never leaves a truncated snapshot
        else:
            try:
                # Atomic no-clobber publish: the link fails if a snapshot
                # appeared after the check above, so the --force refusal
                # holds even for concurrent snapshot invocations.
                os.link(tmp, path)
            except FileExistsError:
                raise ValueError(
                    f"snapshot already exists at {path}; re-pinning requires --force (deliberate act)"
                ) from None
    finally:
        tmp.unlink(missing_ok=True)
    receipt = {
        "event": "snapshot.pinned",
        "actor": actor,
        "digest": snap["digest"],
        "forced": force,
        "signed": key is not None,
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    try:
        with (path.parent / "receipts.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(receipt, sort_keys=True) + "\n")
    except OSError as exc:
        # F-78: the pin has LANDED at this point. Report that in the
        # result (receipt_error) instead of raising, which main would
        # map to usage_error -- implying no pin occurred when a retry
        # without --force would in fact refuse.
        snap["receipt_error"] = f"snapshot pinned but the receipt failed: {exc}"
    return snap


def flag_drift(root: Any, diff: dict[str, Any], *, hitl_root: Any = None) -> dict[str, Any]:
    record: dict[str, Any] = {
        "kind": "tool_surface_drift",
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **diff,
    }
    path = Path(root) / ".gsd" / "_drift" / "flags.jsonl"
    record["flag_path"] = str(path)
    if hitl_root is not None:
        try:
            hq = _load_sibling("hitl_queue")
            if hq is None:
                record["hitl"] = {"error": "hitl_queue module unavailable"}
            else:
                code, payload = hq.enqueue(
                    hitl_root,
                    {
                        "scope": "drift:tool-surface",
                        "statement": "Tool surface drifted pre-dispatch; dispatch is held. Review the drift flag?",
                        "context": json.dumps(diff, sort_keys=True)[:480],
                        "recommended": "hold",
                        "blocking": True,
                        "options": [
                            {
                                "key": "hold",
                                "label": "Hold dispatch",
                                "consequence": "dispatch waits for a human review of the drift",
                            },
                            {
                                "key": "accept",
                                "label": "Accept new surface",
                                "consequence": "snapshot must be re-pinned before dispatch proceeds",
                            },
                        ],
                    },
                )
                record["hitl"] = {"code": code, "key": payload.get("key") if isinstance(payload, dict) else None}
        except Exception as exc:  # the flag record stands; the raise failure is data in it
            record["hitl"] = {"error": str(exc)}
    # The flag line is written AFTER the HITL outcome is known, so the
    # on-disk record carries it too -- not just the returned dict.
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")
    return record


def check(
    surface_file: Any,
    snapshot_file: Any,
    root: Any,
    *,
    hitl_root: Any = None,
    key: bytes | None = None,
) -> tuple[int, dict[str, Any]]:
    if not Path(snapshot_file).is_file():
        # No snapshot pinned is a GATE state (dispatch held, exit 1),
        # not a usage error: the dispatcher must be able to tell
        # "pin a snapshot" apart from "bad arguments" by exit code.
        live = live_surface(surface_file)
        diff: dict[str, Any] = {
            "drift": True,
            "added": sorted(live),
            "removed": [],
            "changed_args": [],
            "unpinned": True,
        }
        record = flag_drift(root, diff, hitl_root=hitl_root)
        return EXIT_DRIFT, {"drift": True, "unpinned": True, **record}
    # A snapshot that cannot be trusted -- unreadable, malformed,
    # edited, badly signed, or unverifiable under the configured key
    # -- is a pre-dispatch GATE failure (dispatch held, flag written),
    # not a usage error: tampering must look like tampering.
    problem: str | None = None
    snap: Any = None
    try:
        snap = json.loads(Path(snapshot_file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problem = f"snapshot unreadable or malformed: {exc}"
    if problem is None:
        if not isinstance(snap, dict) or not isinstance(snap.get("surface"), dict):
            problem = "snapshot is malformed: expected an object with a 'surface' object"
        else:
            try:
                digest_matches = snap.get("digest") == surface_digest(snap["surface"])
            except (TypeError, ValueError) as exc:
                problem = f"snapshot surface cannot be digested: {exc}"
            else:
                if not digest_matches:
                    problem = "snapshot digest does not match its surface (snapshot was edited after pinning)"
                elif "signature" in snap:
                    if key is None:
                        problem = "snapshot is signed but no signing key is configured to verify it"
                    elif not isinstance(snap["signature"], str) or not hmac.compare_digest(
                        snap["signature"].encode("utf-8", "surrogatepass"),
                        _snapshot_mac(snap["digest"], key).encode("ascii"),
                    ):
                        problem = "snapshot signature fails verification"
                elif key is not None:
                    problem = "snapshot is unsigned while a signing key is configured"
    if problem is not None:
        diff = {"drift": True, "added": [], "removed": [], "changed_args": [], "snapshot_error": problem}
        record = flag_drift(root, diff, hitl_root=hitl_root)
        return EXIT_DRIFT, {"drift": True, "snapshot_error": problem, **record}
    live = live_surface(surface_file)
    diff = diff_surfaces(snap["surface"], live)
    if not diff["drift"]:
        return EXIT_OK, {"drift": False, "digest": surface_digest(live)}
    record = flag_drift(root, diff, hitl_root=hitl_root)
    return EXIT_DRIFT, {"drift": True, **record}


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        surface_a = {"alpha": ["x"], "beta": ["y", "z"]}
        surface_b = {"alpha": ["x", "w"], "gamma": []}
        fa, fb = base / "a.json", base / "b.json"
        fa.write_text(json.dumps(surface_a), encoding="utf-8")
        fb.write_text(json.dumps(surface_b), encoding="utf-8")
        snap_path = base / "snap.json"
        write_snapshot(live_surface(fa), snap_path)
        try:
            write_snapshot(live_surface(fa), snap_path)
            checks.append(("re-pin without --force refused", False))
        except ValueError:
            checks.append(("re-pin without --force refused", True))
        code, out = check(fa, snap_path, base)
        checks.append(("undrifted surface passes pre-dispatch", code == EXIT_OK and out["drift"] is False))
        code, out = check(fb, snap_path, base, hitl_root=base)
        checks.append(("drifted surface flagged pre-dispatch", code == EXIT_DRIFT and out["drift"] is True))
        checks.append(
            (
                "diff names added/removed/changed",
                out["added"] == ["gamma"] and out["removed"] == ["beta"] and out["changed_args"] == ["alpha"],
            )
        )
        flags = (base / ".gsd" / "_drift" / "flags.jsonl").read_text(encoding="utf-8")
        checks.append(("drift flag record written", "tool_surface_drift" in flags))
        hitl = out.get("hitl", {})
        checks.append(
            (
                "HITL card raised for the drift (and the flag record carries its key)",
                hitl.get("code") == 0
                and isinstance(hitl.get("key"), str)
                and bool(hitl["key"])
                and hitl["key"] in flags,
            )
        )
        code, out = check(fa, base / "never-pinned.json", base)
        checks.append(
            ("unpinned snapshot holds dispatch (exit 1, not usage)", code == EXIT_DRIFT and out.get("unpinned") is True)
        )
        # Positional swap in a fingerprint dict is drift, not a match.
        reg_a = {"t": {"kind": "gsd", "suite_entry": "s", "ref": "r", "type": "code"}}
        reg_b = {"t": {"kind": "code", "suite_entry": "s", "ref": "r", "type": "gsd"}}
        checks.append(("field-value swap detected as drift", diff_surfaces(reg_a, reg_b)["drift"] is True))
        # Edited snapshot (digest no longer matches) is a gate
        # failure: dispatch held (exit 1) with a flag, not a usage error.
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        snap["surface"]["alpha"] = ["tampered"]
        snap_path.write_text(json.dumps(snap), encoding="utf-8")
        code, out = check(fa, snap_path, base)
        checks.append(("edited snapshot held as drift", code == EXIT_DRIFT and "snapshot_error" in out))
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_DRIFT


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("snapshot", "check"):
        p = sub.add_parser(name)
        p.add_argument("--surface")
        p.add_argument("--snapshot", default=DEFAULT_SNAPSHOT)
        p.add_argument("--root", default=".")
        p.add_argument("--hitl-root")
        p.add_argument("--key-file")
        if name == "snapshot":
            p.add_argument("--force", action="store_true")
            p.add_argument("--actor", default="operator")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.cmd not in ("snapshot", "check"):
        ap.print_usage()
        return EXIT_USAGE
    try:
        if args.cmd == "snapshot":
            snap = write_snapshot(
                live_surface(args.surface),
                args.snapshot,
                force=args.force,
                key=_try_key(args.key_file),
                actor=args.actor,
            )
            print(
                json.dumps(
                    {
                        "snapshot": args.snapshot,
                        "digest": snap["digest"],
                        "tools": len(snap["surface"]),
                        **({"receipt_error": snap["receipt_error"]} if snap.get("receipt_error") else {}),
                    },
                    indent=2,
                    sort_keys=True,
                )
            )
            # F-78: a landed pin with a failed receipt is not a clean
            # success to exit-code-only callers.
            return EXIT_DRIFT if snap.get("receipt_error") else EXIT_OK
        code, out = check(args.surface, args.snapshot, args.root, hitl_root=args.hitl_root, key=_try_key(args.key_file))
        print(json.dumps(out, indent=2, sort_keys=True))
        return code
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "usage_error", "error": str(exc)}), file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
