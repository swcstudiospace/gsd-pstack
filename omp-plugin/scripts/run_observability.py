#!/usr/bin/env python3
"""Run observability for Core runs (Core 40 F6, F8, F10).

Three read-only views over the runner's run records
(``.gsd/<tool>/runs/*.json``, written only by ``runner``):

F6 -- Per-run heartbeat emission / health view. A run's heartbeat is
its last sign of life: the newest of its last transition stamp and
its last transition stamp and
its last ``run.checkpoint`` lifecycle-bus event (the heartbeat a driver
emits between transitions). ``health()`` surfaces every non-terminal
run whose heartbeat gap exceeds the stall threshold as ``stalled``,
with the gap in seconds, and reconciles its totals: live + stalled +
terminal == runs, always, or the view says so.

F8 -- Per-run cost attribution. A run's attributed cost is the raw
counts its record actually carries: wall time (last transition stamp
minus first, in seconds), transition count, verdict-check count and
evidence count. ``costs()`` attributes those per run and reconciles
the attributed totals against an independent raw recount of the
records: the two must agree exactly (``reconciled``), because both
are derived from the same raw fields with no rounding anywhere --
wall times are whole seconds by the runner's stamp format.

F10 -- Run-history query API. ``query()`` filters the store by run id
(substring), tool, status, verdict result, first-transition date
range and wall-time range, and returns the matching runs' FULL
records (plus their attribution), never a summary stub.

Reading is all this module does: it never writes run state.
Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lifecycle_events  # noqa: E402
import runner  # noqa: E402

DEFAULT_STALL_SECONDS = 3600.0


def _parse_stamp(value: Any) -> float | None:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return parsed.timestamp()


def _records(repo: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """All parseable runner run records + the skipped-file report."""
    base = runner.assert_state_path(repo, Path(".gsd"))
    records: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    if not base.is_dir():
        return records, skipped
    base_resolved = base.resolve()
    for path in sorted(base.glob("*/runs/*.json")):
        if not path.resolve().is_relative_to(base_resolved):
            skipped.append({"path": str(path), "error": "escapes the .gsd state path"})
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(record, dict) or runner._record_problem(record):
                raise ValueError("not a runner run record shape")
            record["_path"] = str(path)
            records.append(record)
        except (OSError, ValueError) as exc:
            skipped.append({"path": str(path), "error": str(exc)})
    return records, skipped


def _stamps(record: dict[str, Any]) -> list[float]:
    """The record's parseable transition stamps, chronologically sorted.

    Record order is not trusted: a record whose transitions were written
    out of order still attributes wall time as max - min, and every view
    (health, costs, query) derives first/last from this same ordering."""
    out = []
    for transition in record.get("transitions") or []:
        stamp = _parse_stamp(transition.get("at"))
        if stamp is not None:
            out.append(stamp)
    return sorted(out)


def _heartbeats(repo: Path) -> dict[str, float]:
    """Newest run.checkpoint stamp per run: the heartbeat a driver emits
    between transitions. Transition bus events are not heartbeats -- they
    duplicate the record's own transition stamps, which _last_activity
    already reads from the record itself."""
    newest: dict[str, float] = {}
    events, _ = lifecycle_events.read_events(repo)
    for event in events:
        if event.get("type") != "run.checkpoint":
            continue
        run_id, stamp = event.get("run_id"), _parse_stamp(event.get("at"))
        if isinstance(run_id, str) and stamp is not None:
            newest[run_id] = max(stamp, newest.get(run_id, stamp))
    return newest


def _last_activity(record: dict[str, Any], heartbeats: dict[str, float]) -> float | None:
    stamps = _stamps(record)
    last = stamps[-1] if stamps else None
    bus = heartbeats.get(record["run_id"])
    if bus is not None:
        last = bus if last is None else max(last, bus)
    return last


def health(repo: Path, stall_after: float = DEFAULT_STALL_SECONDS, now: float | None = None) -> dict[str, Any]:
    """F6 health view: per-run heartbeat gaps + reconciled totals."""
    moment = time.time() if now is None else now
    records, skipped = _records(repo)
    heartbeats = _heartbeats(repo)
    runs: list[dict[str, Any]] = []
    counts = {"live": 0, "stalled": 0, "terminal": 0}
    for record in records:
        last = _last_activity(record, heartbeats)
        future_stamp = last is not None and last > moment
        if future_stamp:
            last = moment
        gap = None if last is None else round(moment - last, 3)
        terminal = record["status"] in runner.TERMINAL
        if terminal:
            state = "terminal"
        elif future_stamp:
            # A future-dated stamp is untrustworthy evidence of life:
            # the run reads stalled (flagged), never live on its strength.
            state = "stalled"
        elif last is None:
            # No transition stamp and no bus event: the run has never
            # emitted a heartbeat at all, so it is stalled by definition,
            # not live -- a live reading would hide a dead driver.
            state = "stalled"
        elif gap is not None and gap > stall_after:
            state = "stalled"
        else:
            state = "live"
        counts[state] += 1
        runs.append(
            {
                "run_id": record["run_id"],
                "tool": record["tool"],
                "status": record["status"],
                "state": state,
                "last_activity_at": None
                if last is None
                else datetime.fromtimestamp(last, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "heartbeat_gap_seconds": gap,
                "heartbeat": "none recorded" if last is None else "recorded",
                "future_stamp": future_stamp,
            }
        )
    totals = {"runs": len(records), **counts}
    totals["reconciled"] = totals["runs"] == counts["live"] + counts["stalled"] + counts["terminal"]
    return {"stall_after_seconds": stall_after, "runs": runs, "totals": totals, "skipped": skipped}


def _attribution(record: dict[str, Any]) -> dict[str, Any]:
    stamps = _stamps(record)
    raw_verdict = record.get("verdict")
    verdict: dict[str, Any] = raw_verdict if isinstance(raw_verdict, dict) else {}
    checks: list[Any] = verdict.get("checks") or []
    return {
        "run_id": record["run_id"],
        "tool": record["tool"],
        "status": record["status"],
        "wall_seconds": int(stamps[-1] - stamps[0]) if len(stamps) >= 2 else 0,
        "transitions": len(record.get("transitions") or []),
        "verdict_checks": len(checks),
        "evidence_items": sum(1 for c in checks if isinstance(c, dict) and c.get("evidence")),
    }


def _raw_recount(repo: Path) -> dict[str, int]:
    """Independent F8 recount: re-reads the raw record files from disk and
    recomputes the totals by a different method than _attribution -- wall
    time from the chronological min/max of a fresh strptime parse of the
    raw stamp strings instead of _attribution's epoch-sorted stamps, counts
    taken structurally from a fresh parse. A bug in either computation
    surfaces as reconciled=false."""
    totals = {"wall_seconds": 0, "transitions": 0, "verdict_checks": 0, "evidence_items": 0}
    base = runner.assert_state_path(repo, Path(".gsd"))
    if not base.is_dir():
        return totals
    base_resolved = base.resolve()
    for path in sorted(base.glob("*/runs/*.json")):
        if not path.resolve().is_relative_to(base_resolved):
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict) or runner._record_problem(raw):
            continue
        transitions = raw.get("transitions") or []
        totals["transitions"] += len(transitions)
        stamp_texts = []
        for transition in transitions:
            if not isinstance(transition, dict):
                continue
            try:
                parsed = datetime.strptime(str(transition.get("at")), "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                continue
            stamp_texts.append(parsed.replace(tzinfo=timezone.utc))
        if len(stamp_texts) >= 2:
            totals["wall_seconds"] += int((max(stamp_texts) - min(stamp_texts)).total_seconds())
        raw_verdict = raw.get("verdict")
        verdict: dict[str, Any] = raw_verdict if isinstance(raw_verdict, dict) else {}
        checks: list[Any] = verdict.get("checks") or []
        totals["verdict_checks"] += len(checks)
        totals["evidence_items"] += sum(1 for c in checks if isinstance(c, dict) and bool(c.get("evidence")))
    return totals


def costs(repo: Path) -> dict[str, Any]:
    """F8 cost attribution with an exact raw recount reconciliation."""
    records, skipped = _records(repo)
    per_run = [_attribution(record) for record in records]
    keys = ("wall_seconds", "transitions", "verdict_checks", "evidence_items")
    attributed = {key: sum(entry[key] for entry in per_run) for key in keys}
    raw = _raw_recount(repo)
    return {
        "per_run": per_run,
        "attributed_totals": attributed,
        "raw_totals": raw,
        "reconciled": attributed == raw,
        "skipped": skipped,
    }


def query(
    repo: Path,
    *,
    run_id: str | None = None,
    tool: str | None = None,
    status: str | None = None,
    verdict: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    min_wall: int | None = None,
    max_wall: int | None = None,
) -> dict[str, Any]:
    """F10 history query: full records matching every given filter."""
    records, skipped = _records(repo)
    low = _parse_stamp(f"{date_from}T00:00:00Z") if date_from else None
    high = _parse_stamp(f"{date_to}T23:59:59Z") if date_to else None
    if date_from and low is None:
        raise ValueError(f"invalid --date-from value: {date_from!r} (want YYYY-MM-DD)")
    if date_to and high is None:
        raise ValueError(f"invalid --date-to value: {date_to!r} (want YYYY-MM-DD)")
    matched: list[dict[str, Any]] = []
    for record in records:
        attr = _attribution(record)
        stamps = _stamps(record)
        first = stamps[0] if stamps else None
        result = (record.get("verdict") or {}).get("result") if isinstance(record.get("verdict"), dict) else None
        if run_id and run_id not in record["run_id"]:
            continue
        if tool and record["tool"] != tool:
            continue
        if status and record["status"] != status:
            continue
        if verdict and result != verdict:
            continue
        if low is not None and (first is None or first < low):
            continue
        if high is not None and (first is None or first > high):
            continue
        if min_wall is not None and attr["wall_seconds"] < min_wall:
            continue
        if max_wall is not None and attr["wall_seconds"] > max_wall:
            continue
        full = {k: v for k, v in record.items() if not k.startswith("_")}
        matched.append({"record": full, "attribution": attr})
    return {"matched": len(matched), "runs": matched, "skipped": skipped}


def _fixture_repo(tmp: str) -> tuple[Path, str, str]:
    import lifecycle_fsm

    registry = runner._fixture_registry()
    repo = Path(tmp)
    playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
    playbooks.mkdir(parents=True)
    (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
    (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
    _, out = runner.dispatch(repo, registry, prompt="alpha fix observability probe")
    done_id = out["work_order"]["run_id"]
    runner.transition(repo, registry, done_id, "running")
    runner.transition(repo, registry, done_id, "verifying")
    verdict = {
        "leg": lifecycle_fsm.FIXTURE_LEG,
        "result": "pass",
        "checks": [{"name": "tests", "evidence": {"command": "pytest -q", "exit_code": 0}}],
    }
    runner.transition(repo, registry, done_id, "done", verdict=verdict)
    _, out = runner.dispatch(repo, registry, prompt="beta build observability probe")
    live_id = out["work_order"]["run_id"]
    runner.transition(repo, registry, live_id, "running")
    return repo, done_id, live_id


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo, done_id, live_id = _fixture_repo(tmp)
        view = health(repo)
        by_id = {r["run_id"]: r for r in view["runs"]}
        expect(by_id[done_id]["state"] == "terminal", "F6: completed run is terminal in health view")
        expect(by_id[live_id]["state"] == "live", "F6: fresh running run is live")
        expect(view["totals"]["reconciled"] and view["totals"]["runs"] == 2, "F6: health totals reconcile")
        stalled = health(repo, now=time.time() + 7200)
        by_id = {r["run_id"]: r for r in stalled["runs"]}
        expect(
            by_id[live_id]["state"] == "stalled" and by_id[live_id]["heartbeat_gap_seconds"] > 3600,
            "F6: stalled driver surfaces a heartbeat gap",
        )
        expect(by_id[done_id]["state"] == "terminal", "F6: terminal run never reads stalled")
        report = costs(repo)
        expect(report["reconciled"], "F8: attributed totals reconcile to raw counts exactly")
        done_attr = [e for e in report["per_run"] if e["run_id"] == done_id][0]
        expect(
            done_attr["transitions"] == 4 and done_attr["verdict_checks"] == 1,
            "F8: per-run attribution carries raw transition + check counts",
        )
        found = query(repo, run_id=done_id)
        expect(
            found["matched"] == 1 and found["runs"][0]["record"]["run_id"] == done_id,
            "F10: query by run id returns the full record",
        )
        expect(query(repo, verdict="pass")["matched"] == 1, "F10: query by verdict")
        expect(query(repo, tool="beta-build")["matched"] == 1, "F10: query by tool")
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        expect(query(repo, date_from=today, date_to=today)["matched"] == 2, "F10: query by date")
        expect(query(repo, verdict="fail")["matched"] == 0, "F10: non-matching verdict returns none")
        expect(query(repo, min_wall=0)["matched"] == 2, "F10: query by cost (wall time)")
        expect(query(repo, min_wall=10**9)["matched"] == 0, "F10: cost filter excludes short runs")
        try:
            query(repo, date_from="not-a-date")
            expect(False, "F10: an invalid --date-from raises instead of widening the query")
        except ValueError:
            expect(True, "F10: an invalid --date-from raises instead of widening the query")
    with tempfile.TemporaryDirectory() as tmp:
        ghost_repo = Path(tmp)
        runs_dir = ghost_repo / ".gsd" / "ghost-tool" / "runs"
        runs_dir.mkdir(parents=True)
        ghost = {"run_id": "run-ghost", "tool": "ghost-tool", "status": "running", "transitions": []}
        (runs_dir / "run-ghost.json").write_text(json.dumps(ghost), encoding="utf-8")
        ghost_view = health(ghost_repo)
        expect(
            ghost_view["runs"][0]["state"] == "stalled" and ghost_view["runs"][0]["heartbeat"] == "none recorded",
            "F6: a run with no heartbeat at all reads stalled, never live",
        )
        expect(ghost_view["totals"]["reconciled"], "F6: totals reconcile with a no-heartbeat run present")
    with tempfile.TemporaryDirectory() as tmp:
        future_repo, _, future_live = _fixture_repo(tmp)
        future_view = health(future_repo, now=0.0)
        by_id = {r["run_id"]: r for r in future_view["runs"]}
        expect(
            by_id[future_live]["future_stamp"]
            and by_id[future_live]["heartbeat_gap_seconds"] == 0.0
            and by_id[future_live]["state"] == "stalled",
            "F6: a future-dated stamp is capped, flagged and reads stalled, never fail-open fresh",
        )
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_health = sub.add_parser("health", help="F6 heartbeat health view")
    p_health.add_argument("--stall-after", type=float, default=DEFAULT_STALL_SECONDS)
    sub.add_parser("costs", help="F8 per-run cost attribution + reconciliation")
    p_query = sub.add_parser("query", help="F10 run-history query")
    p_query.add_argument("--run-id")
    p_query.add_argument("--tool")
    p_query.add_argument("--status")
    p_query.add_argument("--verdict")
    p_query.add_argument("--date-from")
    p_query.add_argument("--date-to")
    p_query.add_argument("--min-wall", type=int)
    p_query.add_argument("--max-wall", type=int)
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    try:
        if args.command == "health":
            print(json.dumps(health(args.repo, stall_after=args.stall_after), indent=2))
            return 0
        if args.command == "costs":
            report = costs(args.repo)
            print(json.dumps(report, indent=2))
            return 0 if report["reconciled"] else 1
        if args.command == "query":
            result = query(
                args.repo,
                run_id=args.run_id,
                tool=args.tool,
                status=args.status,
                verdict=args.verdict,
                date_from=args.date_from,
                date_to=args.date_to,
                min_wall=args.min_wall,
                max_wall=args.max_wall,
            )
            print(json.dumps(result, indent=2))
            return 0
    except (OSError, ValueError, runner.RunnerError, runner.GateRefused) as exc:
        print(f"ERROR: {exc}")
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
