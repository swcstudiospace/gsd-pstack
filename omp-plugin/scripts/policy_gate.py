#!/usr/bin/env python3
"""Policy-as-code gates for Core work orders (Core 40 F13).

Policy hits on main are scattered conditionals (phase_loop, pr_merge,
preflight); there is no encoded policy an order is evaluated against.
This module is that gate: policy is a JSON document (data, not code),
and ``evaluate`` checks a work order against it:

* ``forbidden_tools``: orders naming one are refused at every risk tier.
* ``forbidden_flags``: order flags that are always refused.
* ``risk_tiers``: strictness varies by the order's risk score (F32's
  half consumes the same tiers): low risk needs no approvals, medium
  needs one recorded approval, high needs two AND a dry-run-first
  attestation.  A tier's requirements unmet = refusal.
* ``max_cost`` per tier: an order whose forecast cost exceeds its
  tier's cap is refused.

Every refusal writes a refusal record (JSON) into the refusals dir and
returns exit 1; an allowed order returns exit 0 and writes nothing.
The default policy is embedded so the gate works with no policy file;
``--policy FILE`` overrides it.

CLI::

    policy_gate.py evaluate --order FILE [--policy FILE] [--refusals-dir D]
    policy_gate.py --self-test

Exit codes: 0 allowed, 1 refused (refusal record written), 2 usage.
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2

DEFAULT_POLICY: dict[str, Any] = {
    "version": 1,
    "forbidden_tools": ["estate_wide_delete", "credential_export"],
    "forbidden_flags": ["--no-verify", "--force-push-main", "--admin-bypass"],
    "risk_tiers": {
        "low": {
            "max_score": 0.33,
            "approvals_required": 0,
            "dry_run_first": False,
            "max_cost": 50.0,
        },
        "medium": {
            "max_score": 0.66,
            "approvals_required": 1,
            "dry_run_first": False,
            "max_cost": 200.0,
        },
        "high": {
            "max_score": 1.0,
            "approvals_required": 2,
            "dry_run_first": True,
            "max_cost": 1000.0,
        },
    },
}


def tier_for(policy: dict[str, Any], risk_score: float) -> tuple[str, dict[str, Any]]:
    for name in ("low", "medium", "high"):
        tier = policy["risk_tiers"][name]
        if risk_score <= tier["max_score"]:
            return name, tier
    return "high", policy["risk_tiers"]["high"]


def evaluate(order: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    """Return {allowed, tier, violations[]} for ``order`` under ``policy``."""
    violations: list[str] = []
    risk = order.get("risk_score")
    if not isinstance(risk, (int, float)) or isinstance(risk, bool) or not 0.0 <= float(risk) <= 1.0:
        return {
            "allowed": False,
            "tier": None,
            "violations": [f"risk_score must be a number in [0,1]; got {risk!r}"],
        }
    tier_name, tier = tier_for(policy, float(risk))
    tool = order.get("tool")
    if tool in policy.get("forbidden_tools", []):
        violations.append(f"tool {tool!r} is forbidden by policy at every tier")
    for flag in order.get("flags", []) or []:
        if flag in policy.get("forbidden_flags", []):
            violations.append(f"flag {flag!r} is forbidden by policy")
    approvals = order.get("approvals", 0)
    if not isinstance(approvals, int) or approvals < tier["approvals_required"]:
        violations.append(
            f"tier {tier_name} requires {tier['approvals_required']} approval(s); order carries {approvals!r}"
        )
    if tier["dry_run_first"] and not order.get("dry_run_attested"):
        violations.append(f"tier {tier_name} requires a dry-run-first attestation")
    cost = order.get("forecast_cost")
    if cost is not None and (not isinstance(cost, (int, float)) or float(cost) > tier["max_cost"]):
        violations.append(f"forecast_cost {cost!r} exceeds tier {tier_name} cap {tier['max_cost']}")
    return {"allowed": not violations, "tier": tier_name, "violations": violations}


def refuse(order: dict[str, Any], verdict: dict[str, Any], refusals_dir: Any) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    digest = hashlib.sha256(json.dumps(order, sort_keys=True).encode()).hexdigest()[:12]
    path = Path(refusals_dir) / f"refusal-{stamp}-{digest}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "kind": "policy_refusal",
        "at": stamp,
        "tier": verdict["tier"],
        "violations": verdict["violations"],
        "order": order,
    }
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def load_policy(policy_file: Any = None) -> dict[str, Any]:
    if not policy_file:
        return json.loads(json.dumps(DEFAULT_POLICY))
    return json.loads(Path(policy_file).read_text(encoding="utf-8"))


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    policy = load_policy()
    with tempfile.TemporaryDirectory() as td:
        refusals = Path(td) / "refusals"
        low = {"tool": "core_validate", "risk_score": 0.1, "approvals": 0}
        v = evaluate(low, policy)
        checks.append(("low-risk clean order allowed", v["allowed"] and v["tier"] == "low"))
        med = {"tool": "core_dispatch", "risk_score": 0.5, "approvals": 0}
        v = evaluate(med, policy)
        checks.append(
            (
                "medium-risk without approval refused",
                not v["allowed"] and v["tier"] == "medium",
            )
        )
        med_ok = dict(med, approvals=1)
        checks.append(("medium-risk with approval allowed", evaluate(med_ok, policy)["allowed"]))
        high = {"tool": "core_dispatch", "risk_score": 0.9, "approvals": 2}
        v = evaluate(high, policy)
        checks.append(
            (
                "high-risk without dry-run attestation refused",
                not v["allowed"] and any("dry-run" in s for s in v["violations"]),
            )
        )
        high_ok = dict(high, dry_run_attested=True)
        checks.append(("high-risk fully attested allowed", evaluate(high_ok, policy)["allowed"]))
        bad_tool = {"tool": "credential_export", "risk_score": 0.0, "approvals": 99}
        v = evaluate(bad_tool, policy)
        checks.append(("forbidden tool refused at every tier", not v["allowed"]))
        bad_flag = {
            "tool": "core_dispatch",
            "risk_score": 0.1,
            "flags": ["--admin-bypass"],
        }
        checks.append(("forbidden flag refused", not evaluate(bad_flag, policy)["allowed"]))
        costly = {"tool": "core_dispatch", "risk_score": 0.1, "forecast_cost": 5000}
        checks.append(("over-cap cost refused", not evaluate(costly, policy)["allowed"]))
        path = refuse(bad_tool, evaluate(bad_tool, policy), refusals)
        record = json.loads(path.read_text(encoding="utf-8"))
        checks.append(
            (
                "refusal record written with violations",
                record["kind"] == "policy_refusal" and bool(record["violations"]),
            )
        )
        checks.append(
            (
                "strictness varies by risk",
                policy["risk_tiers"]["low"]["approvals_required"] < policy["risk_tiers"]["high"]["approvals_required"],
            )
        )
    failed = [n for n, ok in checks if not ok]
    for n, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {n}")
    print("SELF-TEST OK" if not failed else f"SELF-TEST FAILED: {failed}")
    return EXIT_OK if not failed else EXIT_REFUSED


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("evaluate")
    p.add_argument("--order", required=True)
    p.add_argument("--policy")
    p.add_argument("--refusals-dir", default=".gsd/_policy/refusals")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.cmd != "evaluate":
        ap.print_usage()
        return EXIT_USAGE
    try:
        order = json.loads(Path(args.order).read_text(encoding="utf-8"))
        verdict = evaluate(order, load_policy(args.policy))
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "usage_error", "error": str(exc)}), file=sys.stderr)
        return EXIT_USAGE
    if verdict["allowed"]:
        print(json.dumps({"allowed": True, "tier": verdict["tier"]}, indent=2, sort_keys=True))
        return EXIT_OK
    path = refuse(order, verdict, args.refusals_dir)
    print(
        json.dumps(
            {
                "allowed": False,
                "tier": verdict["tier"],
                "violations": verdict["violations"],
                "refusal_record": str(path),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return EXIT_REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
