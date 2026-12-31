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
* ``approvals`` must be a LIST of approver identities (strings).
  Identities are compared normalised (stripped, casefolded), so case /
  whitespace variants of one approver count once; blank identities
  are refused. A bare integer is refused.
* ``dry_run_attested`` must be exactly ``True`` when the tier requires
  it -- truthy strings/numbers do not attest anything.
* ``forecast_cost`` is REQUIRED, must be a non-bool, finite,
  non-negative number, and must fit the tier's cap. Omitting it does
  not skip the cap.

Trust model, stated plainly: the gate enforces encoded policy over the
order's claims; it does not authenticate the claimants. Approver
identities and the risk score are recorded verbatim in the decision
record so a downstream auditor (F19) can check them; the risk
score itself is computed upstream by the risk router (F32), and
``floor_tier`` in a policy can force a minimum strictness regardless
of the claimed score.

Every decision writes a record (JSON, created exclusively -- never
through a symlink in ANY path component: the records dir is opened
component-by-component with O_NOFOLLOW and the leaf created with
O_EXCL against the anchored dir fd) into the refusals dir: refusals
as ``policy_refusal``, allows as ``policy_allow`` carrying the claims
verbatim, so the audit trail covers allows as well as refusals. An
allow whose record cannot be written does not proceed (exit 2). A
malformed order or policy is a usage error (exit 2), never a
traceback and never an allow.

CLI::

    policy_gate.py evaluate --order FILE [--policy FILE] [--refusals-dir D]
    policy_gate.py --self-test

Exit codes: 0 allowed, 1 refused (refusal record written), 2 usage.
Standard library only.
"""

from __future__ import annotations

import argparse
import errno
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


def _finite_float(value: Any) -> float | None:
    """Return ``float(value)`` for a non-bool int/float that converts to a
    finite float, else None. A JSON integer with hundreds of digits makes
    ``float()`` raise OverflowError (not a ValueError); that is a shape
    refusal here, never a crash."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except OverflowError:
        return None
    return out if math.isfinite(out) else None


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
        score_f = _finite_float(score)
        if score_f is None or not prev_score < score_f <= 1.0:
            raise PolicyError(
                f"tier {name}.max_score must be finite and strictly increasing within (0, 1]; got {score!r}"
            )
        prev_score = score_f
        if tier["dry_run_first"] is True:
            prev_dry = True
        elif prev_dry:
            raise PolicyError("dry_run_first must not relax as risk rises")
        if not isinstance(tier["approvals_required"], int) or isinstance(tier["approvals_required"], bool):
            raise PolicyError(f"tier {name}.approvals_required must be an integer")
        if tier["approvals_required"] < prev_approvals:
            raise PolicyError("approvals_required must not decrease as risk rises")
        prev_approvals = tier["approvals_required"]
        cap_f = _finite_float(tier["max_cost"])
        if cap_f is None or cap_f < 0 or cap_f < prev_cap:
            raise PolicyError("max_cost must be a finite, non-negative number and must not decrease as risk rises")
        prev_cap = cap_f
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
    risk_f = _finite_float(risk)
    if risk_f is None or not 0.0 <= risk_f <= 1.0:
        return {
            "allowed": False,
            "tier": None,
            "violations": [f"risk_score must be a finite number in [0,1]; got {risk!r}"],
        }
    tier_name, tier = tier_for(policy, risk_f)
    tool = order.get("tool")
    if not isinstance(tool, str) or not tool:
        violations.append(f"tool must be a non-empty string; got {tool!r}")
    elif tool.strip().casefold() in {t.strip().casefold() for t in policy.get("forbidden_tools", [])}:
        violations.append(f"tool {tool!r} is forbidden by policy at every tier")
    flags = order.get("flags", [])
    if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
        violations.append(f"flags must be a list of strings; got {flags!r}")
        flags = []
    forbidden_flags = {f.strip().casefold() for f in policy.get("forbidden_flags", [])}
    for flag in flags:
        if flag.strip().casefold() in forbidden_flags:
            violations.append(f"flag {flag!r} is forbidden by policy")
    approvals = order.get("approvals", [])
    if not isinstance(approvals, list) or not all(isinstance(a, str) and a.strip() for a in approvals):
        violations.append(f"approvals must be a list of approver identities; got {approvals!r}")
        approvals = []
    # Distinct approvers are counted on normalised identities: 'ove',
    # 'OVE' and ' ove ' are ONE approver, not three.
    distinct = {a.strip().casefold() for a in approvals}
    if len(distinct) < tier["approvals_required"]:
        violations.append(
            f"tier {tier_name} requires {tier['approvals_required']} distinct approval(s); order carries {len(distinct)}"
        )
    if tier["dry_run_first"] and order.get("dry_run_attested") is not True:
        violations.append(f"tier {tier_name} requires dry_run_attested to be exactly true")
    cost = order.get("forecast_cost")
    cost_f = _finite_float(cost)
    if cost is None:
        violations.append("forecast_cost is required (omission does not skip the cost cap)")
    elif cost_f is None or cost_f < 0:
        violations.append(f"forecast_cost must be a finite, non-negative number; got {cost!r}")
    elif cost_f > tier["max_cost"]:
        violations.append(f"forecast_cost {cost!r} exceeds tier {tier_name} cap {tier['max_cost']}")
    return {"allowed": not violations, "tier": tier_name, "violations": violations}


def _open_records_dir(base: Path) -> int:
    """Open ``base`` as a directory fd, creating missing components.

    Every component is opened with O_NOFOLLOW against the previous
    component's fd, so no symlink -- in the final component, an
    intermediate component, or one swapped in mid-walk -- can redirect
    the record write, and the returned fd anchors the directory the
    leaf is created in.
    """
    if ".." in base.parts:
        raise PolicyError(f"records dir must not contain '..': {base}")
    if base.is_absolute():
        fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
        parts = base.parts[1:]
    else:
        fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY)
        parts = tuple(part for part in base.parts if part != ".")
    try:
        for part in parts:
            try:
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
                os.mkdir(part, 0o755, dir_fd=fd)
                next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except OSError as exc:
                # ELOOP: the component is a symlink. ENOTDIR: with
                # O_NOFOLLOW | O_DIRECTORY a symlink (or a plain file)
                # in the path reports as not-a-directory. Either way the
                # records dir cannot be anchored here -- refuse.
                if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise PolicyError(
                        f"records dir path crosses a symlink or non-directory at {part!r}: {base}"
                    ) from exc
                raise
            os.close(fd)
            fd = next_fd
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    return fd


def _write_record(order: Any, verdict: dict[str, Any], refusals_dir: Any, kind: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = Path(refusals_dir)
    prefix = "refusal" if kind == "policy_refusal" else "allow"
    name = f"{prefix}-{stamp}-{uuid.uuid4().hex[:12]}.json"
    record = {
        "kind": kind,
        "at": stamp,
        "tier": verdict["tier"],
        "violations": verdict["violations"],
        "order": order,
    }
    dir_fd = _open_records_dir(base)
    try:
        # O_EXCL | O_NOFOLLOW against the anchored dir fd: never write
        # through a pre-existing file or symlink.
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd)
    finally:
        os.close(dir_fd)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return base / name


def refuse(order: Any, verdict: dict[str, Any], refusals_dir: Any) -> Path:
    return _write_record(order, verdict, refusals_dir, "policy_refusal")


def record_allow(order: Any, verdict: dict[str, Any], refusals_dir: Any) -> Path:
    return _write_record(order, verdict, refusals_dir, "policy_allow")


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
        checks.append(
            ("huge-integer risk_score refused, no crash", not evaluate(_order(risk_score=10**400), policy)["allowed"])
        )
        checks.append(
            (
                "huge-integer forecast_cost refused, no crash",
                not evaluate(_order(forecast_cost=10**400), policy)["allowed"],
            )
        )
        checks.append(
            (
                "case/whitespace variants of one approver count once",
                not evaluate(
                    _order(tool="core_dispatch", risk_score=0.9, approvals=["ove", " OVE "], dry_run_attested=True),
                    policy,
                )["allowed"],
            )
        )
        checks.append(
            ("whitespace-only approver identity refused", not evaluate(_order(approvals=["  "]), policy)["allowed"])
        )
        ok_order = _order()
        allow_path = record_allow(ok_order, evaluate(ok_order, policy), refusals)
        allow_record = json.loads(allow_path.read_text(encoding="utf-8"))
        checks.append(
            (
                "allow decision recorded for audit",
                allow_record["kind"] == "policy_allow" and allow_record["order"] == ok_order,
            )
        )
        target = Path(td) / "target"
        target.mkdir()
        link = Path(td) / "link"
        link.symlink_to(target, target_is_directory=True)
        try:
            refuse(bad_tool, evaluate(bad_tool, policy), link / "refusals")
            checks.append(("intermediate symlink component refused", False))
        except PolicyError:
            checks.append(("intermediate symlink component refused", not (target / "refusals").exists()))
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
        try:
            allow_path = record_allow(order, verdict, args.refusals_dir)
        except (OSError, PolicyError) as exc:
            # Fail closed: an allow the auditor cannot see does not proceed.
            print(json.dumps({"status": "usage_error", "error": f"allow record failed: {exc}"}), file=sys.stderr)
            return EXIT_USAGE
        print(
            json.dumps(
                {"allowed": True, "tier": verdict["tier"], "decision_record": str(allow_path)},
                indent=2,
                sort_keys=True,
            )
        )
        return EXIT_OK
    try:
        path = refuse(order, verdict, args.refusals_dir)
    except (OSError, PolicyError) as exc:
        payload = {
            "allowed": False,
            "tier": verdict["tier"],
            "violations": verdict["violations"],
            "refusal_record_error": str(exc),
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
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
