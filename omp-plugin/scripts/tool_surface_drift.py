#!/usr/bin/env python3
"""Tool-surface drift detection, pre-dispatch (Core 40 F37).

``harness_drift.py`` diffs the pstack source tree against its harness
mirror -- it is not a tool-surface check and nothing gates dispatch on
it.  This module pins the TOOL SURFACE: the registry's tool names plus
each tool's surface fingerprint (kind, suite entry, entry-point ref and
type), digested as one snapshot.  Before a dispatch, ``check``
recomputes the live surface and compares:

* No drift -> exit 0, dispatch may proceed.
* Drift -> exit 1 and a DRIFT FLAG record is written
  (``<root>/.gsd/_drift/flags.jsonl``, append-only): added/removed
  tools and changed fingerprints are named.  With ``--hitl-root`` the
  flag is also raised as a HITL card question in the queue (the
  matrix's "drift flag / HITL card record" -- either artefact passes).

The snapshot is taken from ``tool_registry.py``'s registry when present,
or from a surface JSON file (``--surface FILE``: ``{tool: [args...]}``)
which is how fixtures exercise it.

CLI::

    tool_surface_drift.py snapshot [--surface FILE] [--snapshot FILE]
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


def surface_digest(surface: dict[str, list[str]]) -> str:
    canonical = json.dumps({k: sorted(v) for k, v in sorted(surface.items())}, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def live_surface(surface_file: Any = None) -> dict[str, list[str]]:
    if surface_file:
        raw = json.loads(Path(surface_file).read_text(encoding="utf-8"))
        return {str(k): sorted(str(a) for a in v) for k, v in raw.items()}
    registry = _load_sibling("tool_registry")
    if registry is None:
        raise ValueError("no --surface file and tool_registry.py not found beside this module")
    data = registry.load_registry(registry.default_registry_path(Path.cwd()))
    surface: dict[str, list[str]] = {}
    for tool in data.get("tools", []):
        name = tool.get("name")
        if not name:
            continue
        fingerprint = [
            str(tool.get("kind", "")),
            str(tool.get("suite_entry", "")),
            str((tool.get("entry_point") or {}).get("ref", "")),
            str((tool.get("entry_point") or {}).get("type", "")),
        ]
        surface[str(name)] = sorted(fingerprint)
    if not surface:
        raise ValueError("registry yielded an empty tool surface")
    return surface


def diff_surfaces(pinned: dict[str, list[str]], live: dict[str, list[str]]) -> dict[str, Any]:
    added = sorted(set(live) - set(pinned))
    removed = sorted(set(pinned) - set(live))
    changed = sorted(k for k in set(pinned) & set(live) if sorted(pinned[k]) != sorted(live[k]))
    return {
        "drift": bool(added or removed or changed),
        "added": added,
        "removed": removed,
        "changed_args": changed,
    }


def write_snapshot(surface: dict[str, list[str]], snapshot_file: Any) -> dict[str, Any]:
    snap = {
        "digest": surface_digest(surface),
        "surface": {k: sorted(v) for k, v in sorted(surface.items())},
    }
    path = Path(snapshot_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snap, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return snap


def flag_drift(root: Any, diff: dict[str, Any], *, hitl_root: Any = None) -> dict[str, Any]:
    record = {
        "kind": "tool_surface_drift",
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **diff,
    }
    path = Path(root) / ".gsd" / "_drift" / "flags.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")
    record["flag_path"] = str(path)
    if hitl_root is not None:
        hq = _load_sibling("hitl_queue")
        if hq is not None:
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
            record["hitl"] = {"code": code, "key": payload.get("key")}
    return record


def check(surface_file: Any, snapshot_file: Any, root: Any, *, hitl_root: Any = None) -> tuple[int, dict[str, Any]]:
    snap = json.loads(Path(snapshot_file).read_text(encoding="utf-8"))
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
        code, out = check(fa, snap_path, base)
        checks.append(
            (
                "undrifted surface passes pre-dispatch",
                code == EXIT_OK and out["drift"] is False,
            )
        )
        code, out = check(fb, snap_path, base, hitl_root=base)
        checks.append(
            (
                "drifted surface flagged pre-dispatch",
                code == EXIT_DRIFT and out["drift"] is True,
            )
        )
        checks.append(
            (
                "diff names added/removed/changed",
                out["added"] == ["gamma"] and out["removed"] == ["beta"] and out["changed_args"] == ["alpha"],
            )
        )
        flags = (base / ".gsd" / "_drift" / "flags.jsonl").read_text(encoding="utf-8")
        checks.append(("drift flag record written", "tool_surface_drift" in flags))
        checks.append(("HITL card raised for the drift", bool(out.get("hitl", {}).get("key"))))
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
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.cmd not in ("snapshot", "check"):
        ap.print_usage()
        return EXIT_USAGE
    try:
        if args.cmd == "snapshot":
            snap = write_snapshot(live_surface(args.surface), args.snapshot)
            print(
                json.dumps(
                    {
                        "snapshot": args.snapshot,
                        "digest": snap["digest"],
                        "tools": len(snap["surface"]),
                    },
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
