#!/usr/bin/env python3
"""Dispatch match-scoring fixtures and dry-run diffing (Core 40 F1 + F2).

Data shapes
-----------
Ranking fixture
    A JSON list of cases: {"brief": str, "expected": [tool, ...]} where
    "expected" is the full designed ranking of the tools that score
    above zero for the brief, best first. Fixtures run against the
    runner's own fixture registry (runner._fixture_registry), so the
    designed order is deterministic and independent of the live
    registry's size.

Score table
    For a brief and a registry, score_table() returns every tool with
    score > 0 as {"tool", "score", "cues_matched"} sorted by score
    descending, ties broken by registry order (the runner's own
    tie-break in _select_tool).

Dry-run diff
    dry_run_diff() dispatches each fixture brief twice against a
    throwaway repo: once with dry_run=True, once for real. The dry
    run's work-order preview is compared with the real run's work
    order after dropping the two fields a dry run cannot mint
    (run_id, record_path). The diff is the list of differing keys;
    the pass condition is an empty diff for every brief, and the
    .gsd/ tree of the target repo must be byte-identical before and
    after the dry run (a dry run creates no run record and writes no
    selection log).

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 fixture/diff failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runner  # noqa: E402
import tool_registry  # noqa: E402

# Fixture briefs over runner._fixture_registry(). The expected ranking
# is the designed order of the tools scoring above zero.
FIXTURES: list[dict[str, Any]] = [
    {
        "brief": "please alpha fix this",
        "expected": ["alpha-fix"],
    },
    {
        "brief": "please beta build this",
        "expected": ["beta-build"],
    },
    {
        # Both tools score 5; the tie breaks by registry order, the
        # runner's own tie-break in _select_tool.
        "brief": "alpha fix and beta build in one pass",
        "expected": ["alpha-fix", "beta-build"],
    },
    {
        "brief": "beta build first, then alpha fix",
        "expected": ["alpha-fix", "beta-build"],
    },
]

# Briefs whose selection is a single tool (never parked), used for the
# dry-run vs real diff proof.
DIFF_FIXTURES: list[dict[str, Any]] = FIXTURES[:2]


def score_table(registry: dict[str, Any], brief: str) -> list[dict[str, Any]]:
    """Every tool scoring above zero for brief, best first."""
    scored = []
    for idx, tool in enumerate(registry["tools"]):
        if tool["name"] == runner.FALLBACK_TOOL:
            continue
        score, matched = runner.score_tool(brief, tool)
        if score > 0:
            scored.append((-score, idx, {"tool": tool["name"], "score": score,
                                         "cues_matched": matched}))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [entry for _neg, _idx, entry in scored]


def check_fixtures(registry: dict[str, Any], fixtures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run the ranking fixtures; one result dict per case."""
    results = []
    for case in fixtures:
        table = score_table(registry, case["brief"])
        ranking = [entry["tool"] for entry in table]
        results.append({
            "brief": case["brief"],
            "expected": case["expected"],
            "ranking": ranking,
            "table": table,
            "match": ranking == case["expected"],
        })
    return results


def _tree_snapshot(root: Path) -> dict[str, str]:
    """Relative path -> content hash for every file under root."""
    import hashlib

    snap: dict[str, str] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        if path.is_file():
            snap[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return snap


def _order_diff(preview: dict[str, Any], real: dict[str, Any]) -> list[str]:
    """Keys on which a dry-run preview and a real work order differ."""
    diff = []
    for key in sorted(set(preview) | set(real)):
        if preview.get(key) != real.get(key):
            diff.append(key)
    return diff


def dry_run_diff(registry: dict[str, Any], fixtures: list[dict[str, Any]],
                 repo: Path) -> list[dict[str, Any]]:
    """Per brief: dry-run vs real work-order diff + persistence proof."""
    results = []
    state_root = repo / runner.STATE_ROOT
    for case in fixtures:
        before = _tree_snapshot(state_root)
        code_dry, dry = runner.dispatch(repo, registry, prompt=case["brief"],
                                         dry_run=True)
        after_dry = _tree_snapshot(state_root)
        code_real, real = runner.dispatch(repo, registry, prompt=case["brief"])
        preview = dry.get("work_order_preview")
        order = real.get("work_order")
        if preview is None or order is None:
            results.append({"brief": case["brief"], "diff": ["<no-order>"],
                            "dry_run_persisted": before != after_dry,
                            "dry_code": code_dry, "real_code": code_real})
            continue
        real_stripped = {k: v for k, v in order.items()
                         if k not in ("run_id", "record_path")}
        results.append({
            "brief": case["brief"],
            "diff": _order_diff(preview, real_stripped),
            "dry_run_persisted": before != after_dry,
            "dry_code": code_dry,
            "real_code": code_real,
            "run_id": order["run_id"],
        })
    return results


def self_test() -> int:
    checks = 0

    def check(cond: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not cond:
            print(f"SELF-TEST FAIL: {label}")
            raise SystemExit(1)

    registry = runner._fixture_registry()
    results = check_fixtures(registry, FIXTURES)
    for result in results:
        check(result["match"],
              f"fixture ranking for {result['brief']!r}: "
              f"{result['ranking']} != {result['expected']}")
    with tempfile.TemporaryDirectory() as tmp:
        diffs = dry_run_diff(registry, DIFF_FIXTURES, Path(tmp))
        for entry in diffs:
            check(entry["diff"] == [],
                  f"dry-run diff for {entry['brief']!r}: {entry['diff']}")
            check(entry["dry_run_persisted"] is False,
                  f"dry run persisted state for {entry['brief']!r}")
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--fixtures", type=Path, default=None,
                        help="ranking fixture JSON (default: built-in, "
                             "run against the runner fixture registry)")
    parser.add_argument("--registry", type=Path, default=None,
                        help="registry file (default: fixture registry "
                             "for --fixtures, else the live registry)")
    parser.add_argument("--live", action="store_true",
                        help="score the fixture briefs against the live "
                             "registry and print the tables (report only)")
    parser.add_argument("--dry-run-diff", action="store_true",
                        help="also run the dry-run vs real diff proof")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    fixtures = FIXTURES
    if args.fixtures is not None:
        fixtures = json.loads(args.fixtures.read_text(encoding="utf-8"))
    if args.live:
        registry_path = args.registry or (
            Path(__file__).resolve().parents[2] / tool_registry.REGISTRY_REL)
        registry = tool_registry.load_registry(registry_path)
        tables = [{"brief": case["brief"],
                   "table": score_table(registry, case["brief"])}
                  for case in fixtures]
        print(json.dumps(tables, indent=2))
        return 0
    registry = runner._fixture_registry()
    if args.registry is not None:
        registry = tool_registry.load_registry(args.registry)
    results = check_fixtures(registry, fixtures)
    ok = all(result["match"] for result in results)
    payload: dict[str, Any] = {"fixtures": results, "match": ok}
    if args.dry_run_diff:
        with tempfile.TemporaryDirectory() as tmp:
            diffs = dry_run_diff(registry, DIFF_FIXTURES, Path(tmp))
        payload["dry_run_diff"] = diffs
        ok = ok and all(entry["diff"] == [] and not entry["dry_run_persisted"]
                        for entry in diffs)
    print(json.dumps(payload, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
