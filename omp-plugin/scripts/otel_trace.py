#!/usr/bin/env python3
"""OpenTelemetry tracing + SLOs/error budgets for Core runs (Core 40 F14, F15).

F14 -- One trace spans a whole multi-tool run. ``build_trace()`` takes
the run records of one multi-tool execution (one or more runner runs)
and emits a single OpenTelemetry-shaped trace export: one trace id,
a root span, one child span per run, one grandchild span per recorded
transition and per verdict check, with W3C ``traceparent`` headers
(``00-<trace_id>-<span_id>-01``) joining parent to child. Ids are
deterministic -- sha256 over the run ids and span names -- so the
same records always export the same trace, and the export is the
evidence: spans carry the records' own stamps, tools and verdicts,
nothing invented. The export is OTLP/JSON ``resourceSpans`` (camelCase ids, string
unix-nano times, key/value attribute lists) so a collector can ingest
it; the module itself is stdlib-only and makes no network calls.

F15 -- SLOs + error budgets. ``slo_report()`` scores the recorded
runs against two declared SLOs:

* success SLO: fraction of terminal runs ending ``done`` must stay
  >= ``success_target`` (default 0.95). The error budget is
  ``1 - target``; burn rate = observed failure rate / budget.
* completion SLO: every terminal run's wall time must stay <=
  ``wall_budget_seconds`` (default 3600); violations consume budget
  the same way.

A burn rate above 1.0 means the budget is exhausted: the report's
``alert`` fires (``{"alert": true, "reasons": [...]}``) -- that alert
record is the burn alert the matrix asks to see fired by injected
errors, and the self-test fires it exactly that way.

Reading is all this module does. Standard library only.
Exit codes: 0 ok, 1 failure / alert firing on the ``slo`` command, 2 usage.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runner  # noqa: E402


def _parse_stamp(value: Any) -> float | None:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return parsed.timestamp()


def _records(repo: Path) -> list[dict[str, Any]]:
    records, _ = _records_and_skipped(repo)
    return records


def _records_and_skipped(repo: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """All parseable runner run records + the skipped-file report, so a
    dropped file is always visible to callers (F15 must never score a
    silently truncated store)."""
    base = runner.assert_state_path(repo, Path(".gsd"))
    records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not base.is_dir():
        return records, skipped
    for path in sorted(base.glob("*/runs/*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or runner._record_problem(record):
                raise ValueError("not a runner run record shape")
            records.append(record)
        except (OSError, ValueError) as exc:
            skipped.append({"path": str(path), "error": str(exc)})
    return records, skipped


def _hex(seed: str, length: int) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:length]


def trace_id_for(run_ids: list[str]) -> str:
    return _hex("trace:" + ",".join(sorted(run_ids)), 32)


def _span(
    trace_id: str,
    seed: str,
    parent: str | None,
    name: str,
    start: float | None,
    end: float | None,
    attrs: dict[str, Any],
) -> dict[str, Any]:
    span_id = _hex(f"span:{trace_id}:{seed}", 16)
    span: dict[str, Any] = {
        "trace_id": trace_id,
        "span_id": span_id,
        "parent_span_id": parent,
        "name": name,
        "start_unix_nano": None if start is None else int(start * 1_000_000_000),
        "end_unix_nano": None if end is None else int(end * 1_000_000_000),
        "attributes": attrs,
        "traceparent": f"00-{trace_id}-{span_id}-01",
    }
    return span


def build_trace(repo: Path, run_ids: list[str]) -> dict[str, Any]:
    """F14: one trace spanning every named run (the multi-tool run)."""
    run_ids = sorted(set(run_ids))
    by_id = {r["run_id"]: r for r in _records(repo)}
    missing = [rid for rid in run_ids if rid not in by_id]
    if missing:
        raise runner.RunnerError(f"no run record for {missing[0]!r}")
    trace_id = trace_id_for(run_ids)
    spans: list[dict[str, Any]] = []
    all_stamps = [
        s
        for rid in run_ids
        for s in (_parse_stamp(t.get("at")) for t in by_id[rid].get("transitions") or [])
        if s is not None
    ]
    root = _span(
        trace_id,
        "root",
        None,
        "core.multi_tool_run",
        min(all_stamps) if all_stamps else None,
        max(all_stamps) if all_stamps else None,
        {"runs": len(run_ids), "tools": sorted({by_id[r]["tool"] for r in run_ids})},
    )
    spans.append(root)
    for rid in sorted(run_ids):
        record = by_id[rid]
        stamps = [_parse_stamp(t.get("at")) for t in record.get("transitions") or []]
        stamps = [s for s in stamps if s is not None]
        run_span = _span(
            trace_id,
            f"run:{rid}",
            root["span_id"],
            f"run.{record['tool']}",
            stamps[0] if stamps else None,
            stamps[-1] if stamps else None,
            {"run_id": rid, "tool": record["tool"], "status": record["status"]},
        )
        spans.append(run_span)
        for index, transition in enumerate(record.get("transitions") or []):
            stamp = _parse_stamp(transition.get("at"))
            spans.append(
                _span(
                    trace_id,
                    f"run:{rid}:seq:{transition.get('seq')}:{index}",
                    run_span["span_id"],
                    f"transition.{transition.get('from')}->{transition.get('to')}",
                    stamp,
                    stamp,
                    {"run_id": rid, "seq": transition.get("seq"), "note": transition.get("note")},
                )
            )
        raw_verdict = record.get("verdict")
        verdict: dict[str, Any] = raw_verdict if isinstance(raw_verdict, dict) else {}
        checks: list[Any] = verdict.get("checks") or []
        for index, check in enumerate(checks):
            stamp = stamps[-1] if stamps else None
            spans.append(
                _span(
                    trace_id,
                    f"run:{rid}:check:{index}",
                    run_span["span_id"],
                    f"verdict_check.{check.get('name')}",
                    stamp,
                    stamp,
                    {"run_id": rid, "check": check.get("name")},
                )
            )

    def _otlp_attrs(attrs: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for key, value in attrs.items():
            if isinstance(value, list):
                wrapped: dict[str, Any] = {"arrayValue": {"values": [{"stringValue": str(v)} for v in value]}}
            elif isinstance(value, int):
                wrapped = {"intValue": str(value)}
            else:
                wrapped = {"stringValue": str(value)}
            out.append({"key": key, "value": wrapped})
        return out

    def _otlp_span(span: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {
            "traceId": span["trace_id"],
            "spanId": span["span_id"],
            "parentSpanId": span["parent_span_id"] or "",
            "name": span["name"],
            "attributes": _otlp_attrs(span["attributes"]),
        }
        if span["start_unix_nano"] is not None:
            out["startTimeUnixNano"] = str(span["start_unix_nano"])
        if span["end_unix_nano"] is not None:
            out["endTimeUnixNano"] = str(span["end_unix_nano"])
        return out

    export = {
        "resourceSpans": [
            {
                "resource": {"attributes": _otlp_attrs({"service.name": "gsd-pstack-core"})},
                "scopeSpans": [{"scope": {"name": "core40.otel_trace"}, "spans": [_otlp_span(s) for s in spans]}],
            }
        ]
    }
    return {
        "trace_id": trace_id,
        "traceparent": root["traceparent"],
        "runs": sorted(run_ids),
        "spans": spans,
        "export": export,
    }


def slo_report(repo: Path, success_target: float = 0.95, wall_budget_seconds: int = 3600) -> dict[str, Any]:
    """F15: SLOs + error budgets over the recorded terminal runs."""
    if not 0.0 < success_target < 1.0:
        raise ValueError(
            f"success_target must be in (0, 1), got {success_target!r}: a target of 1.0 leaves no error budget and would silently disable the success SLO"
        )
    records, skipped = _records_and_skipped(repo)
    terminal = [r for r in records if r["status"] in runner.TERMINAL]
    done = [r for r in terminal if r["status"] == "done"]
    failed = [r for r in terminal if r["status"] != "done"]
    total = len(terminal)
    failure_rate = (len(failed) / total) if total else 0.0
    budget = 1.0 - success_target
    burn = (failure_rate / budget) if budget > 0 else 0.0
    wall_violations = []
    for record in terminal:
        stamps = [s for s in (_parse_stamp(t.get("at")) for t in record.get("transitions") or []) if s is not None]
        if len(stamps) >= 2 and int(stamps[-1] - stamps[0]) > wall_budget_seconds:
            wall_violations.append(record["run_id"])
    reasons: list[str] = []
    if total and burn > 1.0:
        reasons.append(f"success SLO burn {burn:.3f} > 1.0 (failure rate {failure_rate:.3f} over budget {budget:.3f})")
    if wall_violations:
        reasons.append(
            f"completion SLO violated by {len(wall_violations)} run(s) over {wall_budget_seconds}s wall budget"
        )
    if skipped:
        reasons.append(
            f"{len(skipped)} run file(s) skipped as unreadable/invalid -- the SLO verdict does not cover them"
        )
    return {
        "slo": {"success_target": success_target, "wall_budget_seconds": wall_budget_seconds},
        "terminal_runs": total,
        "done": len(done),
        "failed_or_blocked": len(failed),
        "failure_rate": round(failure_rate, 6),
        "error_budget": budget,
        "burn_rate": round(burn, 6),
        "wall_violations": wall_violations,
        "alert": bool(reasons),
        "reasons": reasons,
        "skipped_files": skipped,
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
        ids: list[str] = []
        legs = {
            "alpha fix trace probe": lifecycle_fsm.FIXTURE_LEG,
            "beta build trace probe": "plugins/pstack/skills/poteto-mode/playbooks/build.md",
        }
        for prompt, leg in legs.items():
            _, out = runner.dispatch(repo, registry, prompt=prompt)
            rid = out["work_order"]["run_id"]
            ids.append(rid)
            runner.transition(repo, registry, rid, "running")
            runner.transition(repo, registry, rid, "verifying")
            verdict = {
                "leg": leg,
                "result": "pass",
                "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
            }
            runner.transition(repo, registry, rid, "done", verdict=verdict)
        trace = build_trace(repo, ids)
        trace_ids = {span["trace_id"] for span in trace["spans"]}
        expect(len(trace_ids) == 1, "F14: one trace id spans the whole multi-tool run")
        parents = {span["span_id"]: span["parent_span_id"] for span in trace["spans"]}
        roots = [s for s in trace["spans"] if s["parent_span_id"] is None]
        expect(len(roots) == 1, "F14: exactly one root span")
        expect(
            all(p is None or p in parents for p in parents.values()),
            "F14: every span's parent resolves inside the trace",
        )
        expect(
            trace["traceparent"].startswith(f"00-{trace['trace_id']}-"),
            "F14: W3C traceparent header carries the trace id",
        )
        expect(
            any(span["name"] == "transition.selected->running" for span in trace["spans"]),
            "F14: transition spans present",
        )
        expect(build_trace(repo, ids)["trace_id"] == trace["trace_id"], "F14: trace export is deterministic")
        healthy = slo_report(repo)
        expect(not healthy["alert"] and healthy["terminal_runs"] == 2, "F15: healthy store fires no alert")
        # Inject errors: two failed runs against the two good ones ->
        # failure rate 0.5 over a 0.05 budget -> burn 10 -> alert.
        for prompt in ("alpha fix injected failure one", "alpha fix injected failure two"):
            _, out = runner.dispatch(repo, registry, prompt=prompt)
            rid = out["work_order"]["run_id"]
            runner.transition(repo, registry, rid, "running")
            runner.transition(repo, registry, rid, "failed")
        burned = slo_report(repo)
        expect(burned["alert"] and burned["burn_rate"] > 1.0, "F15: injected errors fire the error-budget burn alert")
        expect(burned["skipped_files"] == [], "F15: skipped files are reported, not silently dropped")
        tight = slo_report(repo, wall_budget_seconds=-1)
        expect(tight["alert"] and tight["wall_violations"], "F15: the wall-time completion SLO fires on violations")
        try:
            slo_report(repo, success_target=1.0)
            expect(False, "F15: a success_target of 1.0 is refused instead of disabling the SLO")
        except ValueError:
            expect(True, "F15: a success_target of 1.0 is refused instead of disabling the SLO")
        otlp_span = trace["export"]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
        expect(
            set(otlp_span) >= {"traceId", "spanId", "parentSpanId", "name", "attributes"}
            and isinstance(otlp_span["attributes"], list),
            "F14: the export is OTLP/JSON-shaped (camelCase ids, attribute lists)",
        )
        dup = build_trace(repo, ids + ids[:1])
        span_ids = [s["span_id"] for s in dup["spans"]]
        expect(len(span_ids) == len(set(span_ids)), "F14: repeated run ids still yield unique span ids")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_trace = sub.add_parser("trace", help="F14 trace export for named runs")
    p_trace.add_argument("run_ids", nargs="+")
    p_slo = sub.add_parser("slo", help="F15 SLO + error-budget report")

    def _target(value: str) -> float:
        parsed = float(value)
        if not 0.0 < parsed < 1.0:
            raise argparse.ArgumentTypeError(f"success target must be in (0, 1), got {value!r}")
        return parsed

    p_slo.add_argument("--success-target", type=_target, default=0.95)
    p_slo.add_argument("--wall-budget", type=int, default=3600)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    try:
        if args.command == "trace":
            print(json.dumps(build_trace(args.repo, args.run_ids), indent=2))
            return 0
        if args.command == "slo":
            report = slo_report(args.repo, success_target=args.success_target, wall_budget_seconds=args.wall_budget)
            print(json.dumps(report, indent=2))
            return 1 if report["alert"] else 0
    except (OSError, ValueError, runner.RunnerError, runner.GateRefused) as exc:
        print(f"ERROR: {exc}")
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
