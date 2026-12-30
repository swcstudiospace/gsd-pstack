#!/usr/bin/env python3
"""Risk-routed gate strictness for Core (Core 40 F32, stdlib only).

One gate depth for every diff wastes the expensive legs on trivia and
under-gates the dangerous changes. This module scores a proposed
order's diff and routes the gate by risk:

* the *score* combines churn (added+deleted lines) with path classes:
  credential/auth, migrations, CI/infra and dependency manifests raise
  risk; docs and tests lower it;
* the *band* (low / medium / high) selects the gate depth: which
  required checks must pass, how many review rounds the order gets,
  and whether a human gate stands in front of it;
* a *policy refusal* sits above the bands (the F13 policy-as-code
  tie): an order whose diff touches credential material (``.env``,
  private keys, token files) is refused outright, whatever its score.

The module is advisory routing, computed pre-dispatch: it reads a diff
description (paths + line counts) and prints the routing verdict. It
executes nothing in the input; paths are data.

Input (``--input FILE`` or ``--files``)::

    {"files": [{"path": str, "additions": int, "deletions": int}, ...]}

Routing verdict::

    {"score", "band", "refused", "reasons": [...],
     "depth": {"required_checks": [...], "review_rounds": int,
               "human_gate": bool}}

Usage:
    gate_strictness.py route --input FILE
    gate_strictness.py route --files a.py,docs/b.md [--added N --deleted N]
    gate_strictness.py --self-test

Exit codes: 0 routed, 1 refused by policy, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Path classes, checked in order; the first match wins for a file.
REFUSAL_PATTERNS = (
    re.compile(r"(^|/)\.env(\.|$)"),
    re.compile(r"\.(pem|key|p12|keystore)$"),
    re.compile(r"(^|/)id_(rsa|ed25519|ecdsa)(\.|$)"),
    re.compile(r"(^|/)(credentials|secrets?)(\.|/|$)"),
    re.compile(r"\.token$"),
)
HIGH_PATTERNS = (
    re.compile(r"(^|/)(auth|security|crypto|session|token)"),  # credential-adjacent code
    re.compile(r"(^|/)migrations?(/|$)"),
    re.compile(r"^\.github/"),
    re.compile(r"(^|/)(package\.json|package-lock\.json|requirements\.txt|Cargo\.lock|go\.mod)$"),
    re.compile(r"(^|/)(Dockerfile|docker-compose[^/]*)$"),
)
LOW_PATTERNS = (
    re.compile(r"\.(md|rst|txt)$"),
    re.compile(r"(^|/)tests?(/|_)"),
    re.compile(r"(^|/)docs?(/|$)"),
)

DEPTHS: dict[str, dict[str, Any]] = {
    "low": {"required_checks": ["foundation"], "review_rounds": 1, "human_gate": False},
    "medium": {
        "required_checks": ["foundation", "kernel-gate"],
        "review_rounds": 2,
        "human_gate": False,
    },
    "high": {
        "required_checks": ["foundation", "kernel-gate", "Ultrathink Muse Review"],
        "review_rounds": 5,
        "human_gate": True,
    },
}


def classify(path: str) -> str:
    """refuse | high | low | normal for one changed path."""
    for pattern in REFUSAL_PATTERNS:
        if pattern.search(path):
            return "refuse"
    for pattern in HIGH_PATTERNS:
        if pattern.search(path):
            return "high"
    for pattern in LOW_PATTERNS:
        if pattern.search(path):
            return "low"
    return "normal"


def route(files: list[dict[str, Any]]) -> dict[str, Any]:
    """Score a diff description and return the routing verdict."""
    reasons: list[str] = []
    refused: list[str] = []
    score = 0
    high_files = 0
    churn = 0
    for row in files:
        path = str(row.get("path", ""))
        additions = int(row.get("additions", 0) or 0)
        deletions = int(row.get("deletions", 0) or 0)
        churn += additions + deletions
        kind = classify(path)
        if kind == "refuse":
            refused.append(path)
        elif kind == "high":
            high_files += 1
            score += 25
        elif kind == "normal":
            score += 5
    if refused:
        reasons.append("credential material in diff: " + ", ".join(sorted(refused)))
    if high_files:
        reasons.append(f"{high_files} high-risk path(s) (+{25 * high_files})")
    score += min(30, churn // 25)
    if churn:
        reasons.append(f"churn {churn} lines (+{min(30, churn // 25)})")
    band = "high" if score >= 50 else "medium" if score >= 20 else "low"
    return {
        "score": score,
        "band": band,
        "refused": bool(refused),
        "reasons": reasons,
        "depth": None if refused else DEPTHS[band],
        "files": len(files),
        "churn": churn,
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    low = route(
        [
            {"path": "docs/guide.md", "additions": 20, "deletions": 2},
            {"path": "tests/test_guide.py", "additions": 30, "deletions": 0},
        ]
    )
    high = route(
        [
            {"path": "omp-plugin/scripts/auth_session.py", "additions": 120, "deletions": 40},
            {"path": ".github/workflows/ci.yml", "additions": 10, "deletions": 2},
        ]
    )
    expect(low["band"] == "low" and not low["refused"], "docs+tests diff routes low")
    expect(high["band"] == "high", "auth + CI diff routes high")
    expect(
        low["depth"] != high["depth"]
        and low["depth"]["review_rounds"] < high["depth"]["review_rounds"]
        and not low["depth"]["human_gate"]
        and high["depth"]["human_gate"],
        "gate depth differs by risk: rounds and human gate route with the band",
    )
    medium = route([{"path": "omp-plugin/scripts/runner.py", "additions": 900, "deletions": 300}])
    expect(
        medium["band"] in ("medium", "high") and medium["depth"]["required_checks"] != low["depth"]["required_checks"],
        "large code churn routes above low",
    )
    violating = route([{"path": "config/.env.production", "additions": 3, "deletions": 0}])
    expect(
        violating["refused"] and violating["depth"] is None and ".env.production" in violating["reasons"][0],
        "an order touching credential material is refused outright",
    )
    key = route([{"path": "deploy/id_ed25519", "additions": 1, "deletions": 0}])
    expect(key["refused"], "a private key path is refused")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_route = sub.add_parser("route", help="route a diff to its gate depth")
    p_route.add_argument("--input", type=Path, default=None)
    p_route.add_argument("--files", default=None, help="comma-separated paths")
    p_route.add_argument("--added", type=int, default=0)
    p_route.add_argument("--deleted", type=int, default=0)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "route":
        try:
            if args.input is not None:
                data = json.loads(args.input.read_text(encoding="utf-8"))
                files = data["files"]
            elif args.files:
                paths = [p.strip() for p in args.files.split(",") if p.strip()]
                per_added = args.added // max(1, len(paths))
                per_deleted = args.deleted // max(1, len(paths))
                files = [{"path": p, "additions": per_added, "deletions": per_deleted} for p in paths]
            else:
                print("route needs --input or --files")
                return 2
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"route failed: {exc}")
            return 2
        verdict = route(files)
        print(json.dumps(verdict, indent=2))
        return 1 if verdict["refused"] else 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
