#!/usr/bin/env python3
"""Tool-surface drift detection, pre-dispatch (Core 40 F37).

``harness_drift.py`` diffs the pstack source tree against its harness
mirror -- it is not a tool-surface check and nothing gates dispatch on
it. This module pins the TOOL SURFACE: each registry tool's name plus a
POSITIONAL fingerprint dict ``{kind, suite_entry, ref, type}`` (a dict,
not a sorted list, so swapping two fields' values is drift, not a
match). ``check`` recomputes the live surface pre-dispatch:

* No drift -> exit 0, dispatch may proceed.
* Drift -> exit 1 and a DRIFT FLAG record is written
  (``<root>/.gsd/_drift/flags.jsonl``, append-only) naming the
  added/removed/changed tools. With ``--hitl-root`` the flag is also
  raised as a HITL question; a failed raise is recorded in the flag
  record, never propagated over the flag itself.

Trust anchor: the snapshot is operator-pinned state. ``snapshot``
REFUSES to overwrite an existing snapshot unless ``--force`` is given,
so re-pinning is always a deliberate act; the snapshot carries the
surface digest so a hand-edited snapshot that no longer matches its
own digest is rejected by ``check``.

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
        if not isinstance(tool, dict) or not tool.get("name"):
            continue
        entry_point = tool.get("entry_point")
        if isinstance(entry_point, dict):
            ref, ep_type = str(entry_point.get("ref", "")), str(entry_point.get("type", ""))
        elif isinstance(entry_point, str):
            ref, ep_type = entry_point, ""
        else:
            ref, ep_type = "", ""
        surface[str(tool["name"])] = {
            "kind": str(tool.get("kind", "")),
            "suite_entry": str(tool.get("suite_entry", "")),
            "ref": ref,
            "type": ep_type,
        }
    if not surface:
        raise ValueError("registry yielded an empty tool surface")
    return surface


def diff_surfaces(pinned: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    added = sorted(set(live) - set(pinned))
    removed = sorted(set(pinned) - set(live))
    changed = sorted(k for k in set(pinned) & set(live) if pinned[k] != live[k])
    return {"drift": bool(added or removed or changed), "added": added, "removed": removed, "changed_args": changed}


def write_snapshot(surface: dict[str, Any], snapshot_file: Any, *, force: bool = False) -> dict[str, Any]:
    path = Path(snapshot_file)
    if path.is_file() and not force:
        raise ValueError(f"snapshot already exists at {path}; re-pinning requires --force (deliberate act)")
    snap = {"digest": surface_digest(surface), "surface": surface}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(snap, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)  # atomic: a crash never leaves a truncated snapshot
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


def check(surface_file: Any, snapshot_file: Any, root: Any, *, hitl_root: Any = None) -> tuple[int, dict[str, Any]]:
    try:
        snap = json.loads(Path(snapshot_file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"snapshot unreadable or malformed: {exc}") from exc
    if not isinstance(snap, dict) or not isinstance(snap.get("surface"), dict):
        raise ValueError("snapshot is malformed: expected an object with a 'surface' object")
    if snap.get("digest") != surface_digest(snap["surface"]):
        raise ValueError("snapshot digest does not match its surface (snapshot was edited after pinning)")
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
        checks.append(("HITL card raised for the drift", bool(out.get("hitl", {}).get("key"))))
        # Positional swap in a fingerprint dict is drift, not a match.
        reg_a = {"t": {"kind": "gsd", "suite_entry": "s", "ref": "r", "type": "code"}}
        reg_b = {"t": {"kind": "code", "suite_entry": "s", "ref": "r", "type": "gsd"}}
        checks.append(("field-value swap detected as drift", diff_surfaces(reg_a, reg_b)["drift"] is True))
        # Edited snapshot (digest no longer matches) is rejected.
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        snap["surface"]["alpha"] = ["tampered"]
        snap_path.write_text(json.dumps(snap), encoding="utf-8")
        try:
            check(fa, snap_path, base)
            checks.append(("edited snapshot rejected", False))
        except ValueError:
            checks.append(("edited snapshot rejected", True))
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
        if name == "snapshot":
            p.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.cmd not in ("snapshot", "check"):
        ap.print_usage()
        return EXIT_USAGE
    try:
        if args.cmd == "snapshot":
            snap = write_snapshot(live_surface(args.surface), args.snapshot, force=args.force)
            print(
                json.dumps(
                    {"snapshot": args.snapshot, "digest": snap["digest"], "tools": len(snap["surface"])},
                    indent=2,
                    sort_keys=True,
                )
            )
            return EXIT_OK
        code, out = check(args.surface, args.snapshot, args.root, hitl_root=args.hitl_root)
        print(json.dumps(out, indent=2, sort_keys=True))
        return code
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "usage_error", "error": str(exc)}), file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
