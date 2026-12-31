#!/usr/bin/env python3
"""Policy-as-code gates for Core work orders (Core 40 F13).

Policy hits on main are scattered conditionals (phase_loop, pr_merge,
preflight); there is no encoded policy an order is evaluated against.
This module is that gate: policy is a JSON document (data, not code),
schema-validated on load, and ``evaluate`` checks a work order against
it with STRICT input validation -- every field the gate relies on is
type-checked, because an unvalidated shape is a bypass:

* ``tool`` must be a string; ``flags`` must be a list of strings (a
  bare string is refused, never iterated by character).
* ``forbidden_tools`` / ``forbidden_flags``: exact matches refused at
  every tier.
* ``risk_score`` must be a non-bool number in [0, 1]; it selects the
  tier. Strictness varies by tier: low needs no approvals, medium one,
  high two AND a dry-run-first attestation.
* ``approvals`` must be a LIST of approver identities (strings); the
  count is its length. A bare integer is refused.
* ``dry_run_attested`` must be exactly ``True`` when the tier requires
  it -- truthy strings/numbers do not attest anything.
* ``forecast_cost`` is REQUIRED, must be a non-bool, finite,
  non-negative number, and must fit the tier's cap. Omitting it does
  not skip the cap.

Trust model, stated plainly: the gate enforces encoded policy over the
order's claims; it does not authenticate the claimants. Approver
identities and the risk score are recorded verbatim in the refusal /
allow output so a downstream auditor (F19) can check them; the risk
score itself is computed upstream by the risk router (F32), and
``floor_tier`` in a policy can force a minimum strictness regardless
of the claimed score.

Every refusal writes a refusal record (JSON, created exclusively --
never through a pre-existing symlink) into the refusals dir; an
allowed order writes nothing. A malformed order or policy is a usage
error (exit 2), never a traceback and never an allow.

CLI::

    policy_gate.py evaluate --order FILE [--policy FILE] [--refusals-dir D]
    policy_gate.py --self-test

Exit codes: 0 allowed, 1 refused (refusal record written), 2 usage.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2

DEFAULT_POLICY: dict[str, Any] = {
    "version": 1,
    "forbidden_tools": ["estate_wide_delete", "credential_export"],
    "forbidden_flags": ["--no-verify", "--force-push-main", "--admin-bypass"],
    "risk_tiers": {
        "low": {"max_score": 0.33, "approvals_required": 0, "dry_run_first": False, "max_cost": 50.0},
        "medium": {"max_score": 0.66, "approvals_required": 1, "dry_run_first": False, "max_cost": 200.0},
        "high": {"max_score": 1.0, "approvals_required": 2, "dry_run_first": True, "max_cost": 1000.0},
    },
}
TIER_ORDER = ("low", "medium", "high")


class PolicyError(ValueError):
    """The policy document is malformed."""


def validate_policy(policy: Any) -> dict[str, Any]:
    if not isinstance(policy, dict):
        raise PolicyError("policy must be a JSON object")
    tiers = policy.get("risk_tiers")
    if not isinstance(tiers, dict) or set(tiers) != set(TIER_ORDER):
        raise PolicyError(f"policy.risk_tiers must define exactly {list(TIER_ORDER)}")
    prev_approvals, prev_cap, prev_score, prev_dry = -1, -1.0, 0.0, False
    for name in TIER_ORDER:
        tier = tiers[name]
        if not isinstance(tier, dict):
            raise PolicyError(f"tier {name} must be an object")
        for field in ("max_score", "approvals_required", "dry_run_first", "max_cost"):
            if field not in tier:
                raise PolicyError(f"tier {name} missing {field}")
        score = tier["max_score"]
        if (
            not isinstance(score, (int, float))
            or isinstance(score, bool)
            or not math.isfinite(float(score))
            or not prev_score < float(score) <= 1.0
        ):
            raise PolicyError(
                f"tier {name}.max_score must be finite and strictly increasing within (0, 1]; got {score!r}"
            )
        prev_score = float(score)
        if tier["dry_run_first"] is True:
            prev_dry = True
        elif prev_dry:
            raise PolicyError("dry_run_first must not relax as risk rises")
        if not isinstance(tier["approvals_required"], int) or isinstance(tier["approvals_required"], bool):
            raise PolicyError(f"tier {name}.approvals_required must be an integer")
        if tier["approvals_required"] < prev_approvals:
            raise PolicyError("approvals_required must not decrease as risk rises")
        prev_approvals = tier["approvals_required"]
        if (
            not isinstance(tier["max_cost"], (int, float))
            or isinstance(tier["max_cost"], bool)
            or not math.isfinite(float(tier["max_cost"]))
            or float(tier["max_cost"]) < 0
            or tier["max_cost"] < prev_cap
        ):
            raise PolicyError("max_cost must be a finite, non-negative number and must not decrease as risk rises")
        prev_cap = float(tier["max_cost"])
        if not isinstance(tier["dry_run_first"], bool):
            raise PolicyError(f"tier {name}.dry_run_first must be a boolean")
    for field in ("forbidden_tools", "forbidden_flags"):
        value = policy.get(field, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise PolicyError(f"policy.{field} must be a list of strings")
    if prev_score != 1.0:
        raise PolicyError("the highest tier's max_score must be exactly 1.0 (every score routable)")
    floor = policy.get("floor_tier")
    if floor is not None and floor not in TIER_ORDER:
        raise PolicyError(f"policy.floor_tier must be one of {list(TIER_ORDER)}")
    return policy


def load_policy(policy_file: Any = None) -> dict[str, Any]:
    if not policy_file:
        data: dict[str, Any] = json.loads(json.dumps(DEFAULT_POLICY))
        return validate_policy(data)
    loaded: Any = json.loads(Path(policy_file).read_text(encoding="utf-8"))
    return validate_policy(loaded)


def tier_for(policy: dict[str, Any], risk_score: float) -> tuple[str, dict[str, Any]]:
    name = "high"
    for candidate in TIER_ORDER:
        if risk_score <= policy["risk_tiers"][candidate]["max_score"]:
            name = candidate
            break
    if prev_score != 1.0:
        raise PolicyError("the highest tier's max_score must be exactly 1.0 (every score routable)")
    floor = policy.get("floor_tier")
    if floor is not None and TIER_ORDER.index(floor) > TIER_ORDER.index(name):
        name = floor
    return name, policy["risk_tiers"][name]


def evaluate(order: Any, policy: dict[str, Any]) -> dict[str, Any]:
    """Return {allowed, tier, violations[]} for ``order`` under ``policy``."""
    if not isinstance(order, dict):
        return {"allowed": False, "tier": None, "violations": ["order must be a JSON object"]}
    violations: list[str] = []
    known = {"tool", "flags", "risk_score", "approvals", "dry_run_attested", "forecast_cost"}
    unknown = sorted(set(order) - known)
    if unknown:
        violations.append(f"unknown order field(s) refused: {unknown}")
    risk = order.get("risk_score")
    if (
        not isinstance(risk, (int, float))
        or isinstance(risk, bool)
        or not math.isfinite(float(risk))
        or not 0.0 <= float(risk) <= 1.0
    ):
        return {
            "allowed": False,
            "tier": None,
            "violations": [f"risk_score must be a finite number in [0,1]; got {risk!r}"],
        }
    tier_name, tier = tier_for(policy, float(risk))
    tool = order.get("tool")
    if not isinstance(tool, str) or not tool:
        violations.append(f"tool must be a non-empty string; got {tool!r}")
    elif tool.strip().casefold() in {t.casefold() for t in policy.get("forbidden_tools", [])}:
        violations.append(f"tool {tool!r} is forbidden by policy at every tier")
    flags = order.get("flags", [])
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        violations.append(f"flags must be a list of strings; got {flags!r}")
        flags = []
    forbidden_flags = {f.casefold() for f in policy.get("forbidden_flags", [])}
    for flag in flags:
        if flag.strip().casefold() in forbidden_flags:
            violations.append(f"flag {flag!r} is forbidden by policy")
    approvals = order.get("approvals", [])
    if not isinstance(approvals, list) or not all(isinstance(a, str) and a for a in approvals):
        violations.append(f"approvals must be a list of approver identities; got {approvals!r}")
        approvals = []
    if len(set(approvals)) < tier["approvals_required"]:
        violations.append(
            f"tier {tier_name} requires {tier['approvals_required']} distinct approval(s); order carries {len(set(approvals))}"
        )
    if tier["dry_run_first"] and order.get("dry_run_attested") is not True:
        violations.append(f"tier {tier_name} requires dry_run_attested to be exactly true")
    cost = order.get("forecast_cost")
    if cost is None:
        violations.append("forecast_cost is required (omission does not skip the cost cap)")
    elif (
        not isinstance(cost, (int, float))
        or isinstance(cost, bool)
        or not math.isfinite(float(cost))
        or float(cost) < 0
    ):
        violations.append(f"forecast_cost must be a finite, non-negative number; got {cost!r}")
    elif float(cost) > tier["max_cost"]:
        violations.append(f"forecast_cost {cost!r} exceeds tier {tier_name} cap {tier['max_cost']}")
    return {"allowed": not violations, "tier": tier_name, "violations": violations}


def refuse(order: Any, verdict: dict[str, Any], refusals_dir: Any) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = Path(refusals_dir)
    if base.is_symlink():
        raise PolicyError(f"refusals dir is a symlink; refusing to write through it: {base}")
    path = base / f"refusal-{stamp}-{uuid.uuid4().hex[:12]}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    if base.is_symlink():
        raise PolicyError(f"refusals dir became a symlink during creation: {base}")
    record = {
        "kind": "policy_refusal",
        "at": stamp,
        "tier": verdict["tier"],
        "violations": verdict["violations"],
        "order": order,
    }
    # O_EXCL: never write through a pre-existing file or symlink.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return path


def _order(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"tool": "core_validate", "risk_score": 0.1, "approvals": [], "forecast_cost": 5.0}
    base.update(over)
    return base


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []
    policy = load_policy()
    with tempfile.TemporaryDirectory() as td:
        refusals = Path(td) / "refusals"
        v = evaluate(_order(), policy)
        checks.append(("low-risk clean order allowed", v["allowed"] and v["tier"] == "low"))
        v = evaluate(_order(tool="core_dispatch", risk_score=0.5), policy)
        checks.append(("medium-risk without approval refused", not v["allowed"] and v["tier"] == "medium"))
        checks.append(
            (
                "medium-risk with named approval allowed",
                evaluate(_order(tool="core_dispatch", risk_score=0.5, approvals=["ove"]), policy)["allowed"],
            )
        )
        v = evaluate(_order(tool="core_dispatch", risk_score=0.9, approvals=["a", "b"]), policy)
        checks.append(
            (
                "high-risk without dry-run attestation refused",
                not v["allowed"] and any("dry_run_attested" in s for s in v["violations"]),
            )
        )
        checks.append(
            (
                "high-risk fully attested allowed",
                evaluate(
                    _order(tool="core_dispatch", risk_score=0.9, approvals=["a", "b"], dry_run_attested=True), policy
                )["allowed"],
            )
        )
        checks.append(
            (
                "truthy string does not attest dry-run",
                not evaluate(
                    _order(tool="core_dispatch", risk_score=0.9, approvals=["a", "b"], dry_run_attested="false"), policy
                )["allowed"],
            )
        )
        checks.append(
            (
                "forbidden tool refused at every tier",
                not evaluate(_order(tool="credential_export", approvals=["a", "b", "c"]), policy)["allowed"],
            )
        )
        checks.append(("forbidden flag refused", not evaluate(_order(flags=["--admin-bypass"]), policy)["allowed"]))
        checks.append(
            ("string flags refused, not char-iterated", not evaluate(_order(flags="--admin-bypass"), policy)["allowed"])
        )
        checks.append(
            (
                "bool approvals refused",
                not evaluate(_order(tool="core_dispatch", risk_score=0.5, approvals=True), policy)["allowed"],
            )
        )
        checks.append(
            (
                "bare-int approvals refused",
                not evaluate(_order(tool="core_dispatch", risk_score=0.5, approvals=1), policy)["allowed"],
            )
        )
        checks.append(
            (
                "missing forecast_cost refused",
                not evaluate({"tool": "core_validate", "risk_score": 0.1}, policy)["allowed"],
            )
        )
        checks.append(
            ("NaN forecast_cost refused", not evaluate(_order(forecast_cost=float("nan")), policy)["allowed"])
        )
        checks.append(("over-cap cost refused", not evaluate(_order(forecast_cost=5000), policy)["allowed"]))
        checks.append(("non-dict order refused", not evaluate(["not", "a", "dict"], policy)["allowed"]))
        bad_tool = _order(tool="credential_export")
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
        try:
            validate_policy({"risk_tiers": {"low": {}}})
            checks.append(("malformed policy rejected", False))
        except PolicyError:
            checks.append(("malformed policy rejected", True))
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
    try:
        path = refuse(order, verdict, args.refusals_dir)
    except OSError as exc:
        print(
            json.dumps(
                {
                    "allowed": False,
                    "tier": verdict["tier"],
                    "violations": verdict["violations"],
                    "refusal_record_error": str(exc),
                }
            ),
            indent=2,
            sort_keys=True,
        )
        return EXIT_REFUSED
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
