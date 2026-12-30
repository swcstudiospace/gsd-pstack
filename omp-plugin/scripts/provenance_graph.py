#!/usr/bin/env python3
"""Verdict provenance graph + loop-health scoring (Core 40 F28, F39).

F28 -- Verdict provenance graph. ``run_graph`` (F21) answers one
run's phase path and verdict provenance. This module chains the
whole provenance end to end for a run::

    selection -> transitions -> lifecycle-bus events (hash chain)
              -> verdict -> checks -> evidence (digests resolved)

``chain()`` walks those links in order, verifies the lifecycle bus
hash chain (``lifecycle_events.verify_chain``) when the run has bus
events, resolves artefact evidence digests against the repo, and
reports ``end_to_end`` only when the required links (selection,
transitions, verdict) are present and every carried link verifies;
missing links are named in ``problems``. ``chain_for_ref()`` finds the chain(s) whose
records mention a reference (a PR number/URL in a transition note or
verdict evidence), so a PR's provenance chain queries the same way.

F39 -- Loop-health scoring. A "loop" here is one tool's recorded
dispatch loop: every recorded run of that tool, scored over the
store. The score is a deterministic 0-100 composite of raw recorded
rates -- completion (done / terminal), failure (failed+blocked /
terminal), stall (non-terminal runs whose last activity is older
than the stall threshold) -- documented here, computed from the
records only, never estimated::

    score = round(100 * completion_rate
                  - 50 * failure_rate
                  - 25 * stall_rate, 3), clamped to [0, 100]

with stall_rate = stalled / all runs of the tool. A tool with no
runs is unscored (absent), not zero. ``loop_health()`` returns the
per-tool scores, their components, and the store-wide score computed
from the pooled components the same way.

Reading is all this module does. Standard library only.
Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lifecycle_events  # noqa: E402
import run_graph  # noqa: E402
import runner  # noqa: E402

DEFAULT_STALL_SECONDS = 3600.0


def _parse_stamp(value: Any) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def chain(repo: Path, run_id: str) -> dict[str, Any]:
    """F28: the end-to-end provenance chain for one run."""
    record, _ = runner.find_run(repo, run_id)
    graph = run_graph.query_run(repo, run_id)
    links: list[dict[str, Any]] = []
    links.append(
        {
            "kind": "selection",
            "mode": (record.get("selection") or {}).get("mode"),
            "rationale": (record.get("selection") or {}).get("rationale"),
        }
    )
    for transition in record.get("transitions") or []:
        links.append(
            {
                "kind": "transition",
                "seq": transition.get("seq"),
                "from": transition.get("from"),
                "to": transition.get("to"),
                "at": transition.get("at"),
                "note": transition.get("note"),
            }
        )
    events = lifecycle_events.events_for(repo, run_id)
    chain_state: dict[str, Any] = {"events": len(events), "verified": None}
    if events:
        verdict = lifecycle_events.verify_chain(repo)
        chain_state["verified"] = bool(verdict.get("ok"))
        for event in events:
            links.append(
                {
                    "kind": "bus_event",
                    "seq": event.get("seq"),
                    "type": event.get("type"),
                    "at": event.get("at"),
                    "digest": event.get("digest"),
                    "prev_digest": event.get("prev_digest"),
                }
            )
    provenance = graph.get("verdict_provenance")
    if provenance:
        links.append({"kind": "verdict", "result": provenance.get("result"), "leg": provenance.get("leg")})
        for check in provenance.get("checks") or []:
            links.append(
                {
                    "kind": "evidence",
                    "check": check.get("check"),
                    "evidence_kind": check.get("kind"),
                    "ref": check.get("ref"),
                    "exists": check.get("exists"),
                    "digest": check.get("digest"),
                }
            )
    problems: list[str] = []
    if chain_state["verified"] is False:
        problems.append("lifecycle bus hash chain does not verify")
    raw_selection = record.get("selection")
    selection: dict[str, Any] = raw_selection if isinstance(raw_selection, dict) else {}
    if not selection.get("mode"):
        problems.append("no selection link: the record carries no selection mode")
    if not (record.get("transitions") or []):
        problems.append("no transition links: the record carries no transitions")
    if not provenance:
        problems.append("no verdict link: the record carries no verdict provenance")
    if provenance:
        for check in provenance.get("checks") or []:
            if check.get("kind") == "artefact" and not check.get("exists"):
                problems.append(f"artefact evidence does not resolve: {check.get('ref')}")
    return {
        "run_id": run_id,
        "tool": record["tool"],
        "status": record["status"],
        "phase_path": graph.get("phase_path"),
        "bus_chain": chain_state,
        "links": links,
        "problems": problems,
        "end_to_end": not problems,
    }


def _ref_fields(record: dict[str, Any]) -> list[str]:
    """The structured fields a reference may legitimately appear in:
    selection rationale, transition notes and verdict evidence values.
    Raw file text is never searched, so a ref cannot match a run id, a
    digest or an unrelated number."""
    fields: list[str] = []
    raw_selection = record.get("selection")
    selection: dict[str, Any] = raw_selection if isinstance(raw_selection, dict) else {}
    rationale = selection.get("rationale")
    if isinstance(rationale, str):
        fields.append(rationale)
    for transition in record.get("transitions") or []:
        if isinstance(transition, dict) and isinstance(transition.get("note"), str):
            fields.append(transition["note"])
    raw_verdict = record.get("verdict")
    verdict: dict[str, Any] = raw_verdict if isinstance(raw_verdict, dict) else {}
    for check in verdict.get("checks") or []:
        if isinstance(check, dict):
            fields.append(json.dumps(check.get("evidence"), sort_keys=True, default=str))
    return fields


def chain_for_ref(repo: Path, ref: str) -> dict[str, Any]:
    """F28: chains for every run whose structured fields mention ``ref``
    as a whole token (e.g. a PR number), never as a raw substring."""
    base = runner.assert_state_path(repo, Path(".gsd"))
    hits: list[str] = []
    pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(ref) + r"(?![A-Za-z0-9])")
    if base.is_dir():
        for path in sorted(base.glob("*/runs/*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(record, dict) and record.get("run_id"):
                if any(pattern.search(field) for field in _ref_fields(record)):
                    hits.append(record["run_id"])
    return {"ref": ref, "runs": hits, "chains": [chain(repo, rid) for rid in hits]}


def _score(done: int, bad: int, terminal: int, stalled: int, total: int) -> dict[str, Any]:
    completion = (done / terminal) if terminal else 0.0
    failure = (bad / terminal) if terminal else 0.0
    stall = (stalled / total) if total else 0.0
    score = max(0.0, min(100.0, round(100 * completion - 50 * failure - 25 * stall, 3)))
    return {
        "runs": total,
        "terminal": terminal,
        "done": done,
        "failed_or_blocked": bad,
        "stalled": stalled,
        "completion_rate": round(completion, 6),
        "failure_rate": round(failure, 6),
        "stall_rate": round(stall, 6),
        "score": score,
    }


def loop_health(repo: Path, stall_after: float = DEFAULT_STALL_SECONDS, now: float | None = None) -> dict[str, Any]:
    """F39: loop-health scores over the recorded loops (per tool + pooled)."""
    moment = time.time() if now is None else now
    base = runner.assert_state_path(repo, Path(".gsd"))
    heartbeats: dict[str, float] = {}
    events, _ = lifecycle_events.read_events(repo)
    for event in events:
        stamp = _parse_stamp(event.get("at"))
        if isinstance(event.get("run_id"), str) and stamp is not None:
            heartbeats[event["run_id"]] = max(stamp, heartbeats.get(event["run_id"], stamp))
    per_tool: dict[str, dict[str, int]] = {}
    if base.is_dir():
        for path in sorted(base.glob("*/runs/*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(record, dict) or runner._record_problem(record):
                continue
            bucket = per_tool.setdefault(record["tool"], {"done": 0, "bad": 0, "terminal": 0, "stalled": 0, "total": 0})
            bucket["total"] += 1
            if record["status"] in runner.TERMINAL:
                bucket["terminal"] += 1
                if record["status"] == "done":
                    bucket["done"] += 1
                else:
                    bucket["bad"] += 1
            else:
                stamps = [_parse_stamp(t.get("at")) for t in record.get("transitions") or []]
                stamps = [s for s in stamps if s is not None]
                last = stamps[-1] if stamps else None
                bus = heartbeats.get(record["run_id"])
                if bus is not None:
                    last = bus if last is None else max(last, bus)
                if last is None or moment - last > stall_after:
                    bucket["stalled"] += 1
    tools = {
        name: _score(b["done"], b["bad"], b["terminal"], b["stalled"], b["total"])
        for name, b in sorted(per_tool.items())
    }
    bus_verified: bool | None = None
    if events:
        bus_verified = bool(lifecycle_events.verify_chain(repo).get("ok"))
    pooled = {"done": 0, "bad": 0, "terminal": 0, "stalled": 0, "total": 0}
    for bucket in per_tool.values():
        for key in pooled:
            pooled[key] += bucket[key]
    overall = (
        _score(pooled["done"], pooled["bad"], pooled["terminal"], pooled["stalled"], pooled["total"])
        if pooled["total"]
        else None
    )
    return {
        "tools": tools,
        "overall": overall,
        "bus_chain_verified": bus_verified,
        "scores_basis": "recorded runs; bus hash chain verified"
        if bus_verified
        else "recorded runs; bus hash chain NOT verified -- scores are descriptive only",
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    import lifecycle_fsm

    registry = runner._fixture_registry()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        _, out = runner.dispatch(repo, registry, prompt="alpha fix provenance probe")
        done_id = out["work_order"]["run_id"]
        lifecycle_events.drive_transition(repo, registry, done_id, "running", note="opened for PR #999")
        lifecycle_events.drive_transition(repo, registry, done_id, "verifying")
        verdict = {
            "leg": lifecycle_fsm.FIXTURE_LEG,
            "result": "pass",
            "checks": [
                {"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}},
                {"name": "playbook", "evidence": {"artefact": lifecycle_fsm.FIXTURE_LEG}},
            ],
        }
        lifecycle_events.drive_transition(repo, registry, done_id, "done", verdict=verdict)
        result = chain(repo, done_id)
        kinds = [link["kind"] for link in result["links"]]
        expect(result["end_to_end"], "F28: provenance chain queries end to end")
        expect(
            kinds[0] == "selection"
            and "transition" in kinds
            and "bus_event" in kinds
            and "verdict" in kinds
            and "evidence" in kinds,
            "F28: chain carries selection/transitions/bus events/verdict/evidence links",
        )
        expect(result["bus_chain"]["verified"] is True, "F28: lifecycle bus hash chain verifies")
        by_ref = chain_for_ref(repo, "#999")
        expect(by_ref["runs"] == [done_id], "F28: a PR reference finds its run's chain")
        _, out = runner.dispatch(repo, registry, prompt="beta build loop health probe")
        live_id = out["work_order"]["run_id"]
        runner.transition(repo, registry, live_id, "running")
        scores = loop_health(repo)
        expect(scores["tools"]["alpha-fix"]["score"] == 100.0, "F39: a clean loop scores 100")
        expect(
            scores["overall"] is not None and scores["overall"]["runs"] == 2,
            "F39: pooled score computes over recorded loops",
        )
        stalled = loop_health(repo, now=time.time() + 7200)
        expect(
            stalled["tools"]["beta-build"]["stalled"] == 1 and stalled["tools"]["beta-build"]["score"] < 100.0,
            "F39: a stalled loop's score drops",
        )
        expect(scores["bus_chain_verified"] is True, "F39: loop health reports the bus hash-chain verification")
        live_chain = chain(repo, live_id)
        expect(
            not live_chain["end_to_end"] and any("verdict" in problem for problem in live_chain["problems"]),
            "F28: a run with no verdict is not end-to-end, and the missing link is named",
        )
        expect(chain_for_ref(repo, "99")["runs"] == [], "F28: a partial number does not match a PR reference")
        expect(
            _parse_stamp("2026-01-01T00:00:00.500Z") is not None
            and _parse_stamp("2026-01-01T00:00:00+00:00") is not None,
            "F39: fractional-second and offset stamps parse",
        )
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_chain = sub.add_parser("chain", help="F28 provenance chain for a run")
    p_chain.add_argument("run_id")
    p_ref = sub.add_parser("chain-for-ref", help="F28 provenance chains mentioning a reference (e.g. a PR)")
    p_ref.add_argument("ref")
    p_health = sub.add_parser("loop-health", help="F39 loop-health scores")
    p_health.add_argument("--stall-after", type=float, default=DEFAULT_STALL_SECONDS)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    try:
        if args.command == "chain":
            result = chain(args.repo, args.run_id)
            print(json.dumps(result, indent=2))
            return 0 if result["end_to_end"] else 1
        if args.command == "chain-for-ref":
            print(json.dumps(chain_for_ref(args.repo, args.ref), indent=2))
            return 0
        if args.command == "loop-health":
            print(json.dumps(loop_health(args.repo, stall_after=args.stall_after), indent=2))
            return 0
    except (OSError, ValueError, runner.RunnerError, runner.GateRefused) as exc:
        print(f"ERROR: {exc}")
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
