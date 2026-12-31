#!/usr/bin/env python3
"""Chaos drills over the Core resilience features (Core 40 F18).

The drill suite runs three injected failures against FIXTURE state in a
caller-supplied work dir (never a live store, never a live process):

* ``killed-driver`` -- a run is created and moved to ``running`` through
  the ``run_record`` API; every in-memory reference is dropped (the
  simulated kill). The run must be rediscovered from disk via
  ``find_resumable`` and closed through the sanctioned transition +
  ``save_run`` path.
* ``wedged-runner`` -- a tool call that always times out is driven
  through the F17 circuit breaker: the breaker trips open, further
  calls fail fast without reaching the tool, and once the tool recovers
  and the reset elapses the breaker half-opens and closes.
* ``full-disk`` -- the fixture state dir is filled to a byte quota; an
  F20 backup that cannot fit is refused BEFORE copying (no partial
  backup survives), then, with space freed, backup + restore to a
  fresh location diff clean against the manifest.

Closing proof, shared with F36/F20: the killed-driver run is sealed
before the kill and replayed after recovery -- the replay must be
identical at every seam; the full-disk drill's restore must diff clean;
and the suite files a CLAIM REGISTER accounting for the wave's six
features (F11, F16, F17, F18, F20, F36) with the drill evidence for
each. The whole report is deterministic for a fixed work dir layout
(injected clocks everywhere a timestamp could leak in).

Standard library only. Exit codes: 0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import circuit_breaker  # noqa: E402
import disaster_recovery  # noqa: E402
import fair_queue  # noqa: E402
import run_record  # noqa: E402
import run_replay  # noqa: E402
import verdict_gate  # noqa: E402
import workbook_versions  # noqa: E402

__all__ = ["run_drills", "drills_ok", "self_test", "main"]

EPOCH = 1700000000


def _drill_killed_driver(work: Path) -> dict[str, Any]:
    runs_dir = work / "runs"
    record = run_record.create_run(
        runs_dir,
        run_id="drill-killed-driver",
        tool="ralph-exec",
        selection={"mode": "explicit"},
        now=EPOCH,
    )
    # State moves only through the sanctioned run_record transition API; the
    # transitions list is the seam log run_replay consumes (its own format).
    run_record.transition(record, "running", now=EPOCH + 10)
    record.setdefault("transitions", []).append(
        {"seq": 1, "from": "planned", "to": "running", "at": "2023-11-14T22:13:20Z", "note": "dispatch"}
    )
    run_record.save_run(record, runs_dir, now=EPOCH + 10)
    # The kill: every in-memory reference is dropped here.
    del record
    resumable = run_record.find_resumable(runs_dir)
    found = [r for r in resumable if r["run_id"] == "drill-killed-driver"]
    if len(found) != 1:
        return {
            "drill": "killed-driver",
            "ok": False,
            "reason": "run not rediscovered from disk",
            "rediscovered": False,
            "sealed_seams": 0,
            "replay_identical": False,
            "first_divergence": None,
        }
    recovered = found[0]
    recovered["transitions"].append(
        {"seq": 2, "from": "running", "to": "done", "at": "2023-11-14T22:15:20Z", "note": "recovered"}
    )
    # Completion goes through the verdict gate: a passing verdict for the
    # drill workbook, then the sanctioned transition to done.
    evidence = work / "drill-evidence.txt"
    evidence.write_text("killed-driver drill evidence\n", encoding="utf-8")
    recovered["verdicts"] = [verdict_gate.make_verdict("drill-workbook", "pass", evidence, ["drill-gate"])]
    entry = {"name": "ralph-exec", "workbooks": ["drill-workbook"]}
    run_record.transition(recovered, "done", entry, now=EPOCH + 60)
    run_record.save_run(recovered, runs_dir, now=EPOCH + 60)
    sealed = run_replay.seal(runs_dir, "drill-killed-driver")
    replayed = run_replay.replay(runs_dir, "drill-killed-driver")
    return {
        "drill": "killed-driver",
        "ok": bool(replayed["identical"]),
        "rediscovered": True,
        "sealed_seams": len(sealed["seams"]),
        "replay_identical": replayed["identical"],
        "first_divergence": replayed["first_divergence"],
    }


def _drill_wedged_runner(work: Path) -> dict[str, Any]:
    now = [5000.0]
    breaker = circuit_breaker.CircuitBreaker(
        "wedged-tool", failure_threshold=2, reset_seconds=5.0, clock=lambda: now[0]
    )
    reached = {"count": 0}
    wedged = {"on": True}

    def tool() -> str:
        reached["count"] += 1
        if wedged["on"]:
            raise TimeoutError("tool wedged: no response")
        return "responded"

    outcomes: list[str] = []
    for _ in range(3):
        try:
            outcomes.append(breaker.call(tool))
        except circuit_breaker.BreakerOpen:
            outcomes.append("refused-open")
        except TimeoutError:
            outcomes.append("timeout")
    reached_while_open = reached["count"]
    wedged["on"] = False
    now[0] += 5.0
    try:
        outcomes.append(breaker.call(tool))
    except Exception as exc:  # pragma: no cover - narrated below
        outcomes.append(f"error:{type(exc).__name__}")
    cycle = [(e["from"], e["to"]) for e in breaker.cycle_log]
    ok = (
        outcomes == ["timeout", "timeout", "refused-open", "responded"]
        and reached_while_open == 2
        and breaker.state == circuit_breaker.CLOSED
        and cycle == [("closed", "open"), ("open", "half-open"), ("half-open", "closed")]
    )
    return {
        "drill": "wedged-runner",
        "ok": ok,
        "outcomes": outcomes,
        "tool_reached_while_open": reached_while_open,
        "breaker_final_state": breaker.state,
        "cycle_log": breaker.cycle_log,
    }


def _drill_full_disk(work: Path) -> dict[str, Any]:
    state = work / "state"
    (state / "runs").mkdir(parents=True, exist_ok=True)
    payload = b"x" * 4096
    (state / "runs" / "run-a.json").write_bytes(payload)
    (state / "runner.json").write_text('{"status": "idle"}\n', encoding="utf-8")
    # Simulate the full disk through the backup's free-space probe:
    # the refusal must land before any file is copied.
    try:
        disaster_recovery.backup(state, work / "backup-blocked", free_bytes=lambda _p: 0)
        refused = False
    except disaster_recovery.RecoveryError:
        refused = True
    partial_left = (work / "backup-blocked").exists()
    ticks = iter([10.0, 10.5, 20.0, 21.0])
    manifest = disaster_recovery.backup(state, work / "backup", now=lambda: next(ticks))
    restored = disaster_recovery.restore(work / "backup", work / "restored", now=lambda: next(ticks))
    ok = refused and not partial_left and restored["clean"]
    return {
        "drill": "full-disk",
        "ok": ok,
        "backup_refused_when_full": refused,
        "partial_backup_left_behind": partial_left,
        "backup_files": manifest["file_count"],
        "restore_clean": restored["clean"],
        "restore_diffs": restored["diffs"],
        "restore_duration_s": restored["duration_s"],
    }


def _claim(feature: str, name: str, ok: bool, evidence: dict[str, Any]) -> dict[str, Any]:
    """One claim: 'landed' only when its exercising drill/exercise passed."""
    return {"feature": feature, "name": name, "claim": "landed" if ok else "not-landed", "evidence": evidence}


def _claim_register(work: Path, drills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-feature claims for the wave, each tied to drill evidence."""
    by_name = {d["drill"]: d for d in drills}
    wedged = by_name.get("wedged-runner", {})
    disk = by_name.get("full-disk", {})
    killed = by_name.get("killed-driver", {})
    # F11 and F16 are exercised directly (they are not failure drills).
    wb = workbook_versions.exercise(work / "workbook-versions.json")
    fq = fair_queue.load_test()
    wb_ok = (
        wb["versions"] == {"v1": 1, "v2": 2}
        and wb["promoted_stable"] == wb["versions"]["v2"]
        and wb["rolled_back_to"] == wb["versions"]["v1"]
        and wb["canary_split_200_keys"]["canary"] > 0
        and wb["canary_split_200_keys"]["stable"] > 0
        and len(wb["promotion_log"]) > 0
    )
    return [
        _claim(
            "F11",
            "Workbook versioning + canary rollout",
            wb_ok,
            {
                "promoted_stable": wb["promoted_stable"],
                "rolled_back_to": wb["rolled_back_to"],
                "log_events": len(wb["promotion_log"]),
            },
        ),
        _claim(
            "F16",
            "Backpressure + fair queueing",
            bool(fq["within_bound"]),
            {
                "max_deviation": fq["max_deviation"],
                "bound": fq["bound"],
                "within_bound": fq["within_bound"],
                "total_refused": fq["total_refused"],
            },
        ),
        _claim(
            "F17",
            "Circuit breakers on tool calls",
            bool(wedged.get("ok")),
            {
                "drill": "wedged-runner",
                "breaker_final_state": wedged.get("breaker_final_state"),
                "cycle": [(e["from"], e["to"]) for e in wedged.get("cycle_log", [])],
            },
        ),
        _claim(
            "F18",
            "Chaos drills",
            all(d["ok"] for d in drills),
            {"drills": [d["drill"] for d in drills], "all_ok": all(d["ok"] for d in drills)},
        ),
        _claim(
            "F20",
            "Disaster recovery",
            bool(disk.get("ok")),
            {
                "drill": "full-disk",
                "restore_clean": disk.get("restore_clean"),
                "backup_refused_when_full": disk.get("backup_refused_when_full"),
            },
        ),
        _claim(
            "F36",
            "Deterministic replay",
            bool(killed.get("ok")),
            {
                "drill": "killed-driver",
                "replay_identical": killed.get("replay_identical"),
                "seams": killed.get("sealed_seams"),
            },
        ),
    ]


_DRILL_DEFAULTS: dict[str, dict[str, Any]] = {
    "killed-driver": {"rediscovered": False, "sealed_seams": 0, "replay_identical": False, "first_divergence": None},
    "wedged-runner": {"outcomes": [], "tool_reached_while_open": 0, "breaker_final_state": "unknown", "cycle_log": []},
    "full-disk": {
        "backup_refused_when_full": False,
        "partial_backup_left_behind": False,
        "backup_files": 0,
        "restore_clean": False,
        "restore_diffs": [],
        "restore_duration_s": 0.0,
    },
}


def _run_isolated(name: str, drill: Any, work: Path) -> dict[str, Any]:
    """Run one drill; an exception becomes a failed drill, never a suite abort."""
    try:
        result: dict[str, Any] = drill(work)
        return result
    except Exception as exc:  # a drill that crashes has failed its drill
        return {"drill": name, "ok": False, "error": f"{type(exc).__name__}: {exc}", **_DRILL_DEFAULTS[name]}


def run_drills(work_dir: Path) -> dict[str, Any]:
    """Run the full suite under ``work_dir`` and return the report."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    drills = [
        _run_isolated("killed-driver", _drill_killed_driver, work / "killed"),
        _run_isolated("wedged-runner", _drill_wedged_runner, work / "wedged"),
        _run_isolated("full-disk", _drill_full_disk, work / "disk"),
    ]
    claims = _claim_register(work, drills)
    return {"drills": drills, "all_ok": all(d["ok"] for d in drills), "claims": claims}


def drills_ok(report: dict[str, Any]) -> bool:
    return bool(report.get("all_ok")) and all(c.get("claim") == "landed" for c in report.get("claims", []))


def _self_test() -> int:
    checks: list[tuple[str, bool]] = []

    def check(name: str, cond: bool) -> None:
        checks.append((name, bool(cond)))

    with tempfile.TemporaryDirectory() as tmp:
        report = run_drills(Path(tmp) / "drills")
        check("all three drills pass", report["all_ok"])
        check(
            "drill set is killed-driver / wedged-runner / full-disk",
            [d["drill"] for d in report["drills"]] == ["killed-driver", "wedged-runner", "full-disk"],
        )
        check(
            "claim register covers the six wave features",
            [c["feature"] for c in report["claims"]] == ["F11", "F16", "F17", "F18", "F20", "F36"],
        )
        check("drills_ok agrees", drills_ok(report))
        again = run_drills(Path(tmp) / "drills2")
        check("drill report is deterministic", again == report)
    failed = [name for name, ok in checks if not ok]
    for name, ok in checks:
        print(f"{'ok' if ok else 'FAIL'}: {name}")
    print(f"chaos_drills self-test: {len(checks) - len(failed)}/{len(checks)} checks ok")
    return 1 if failed else 0


def self_test() -> int:
    return _self_test()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chaos drills over the resilience features (Core 40 F18).")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--work-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None, help="write the drill report JSON here")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.work_dir is None:
        parser.print_usage(sys.stderr)
        return 2
    report = run_drills(args.work_dir)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=args.out.parent, delete=False, encoding="utf-8") as fh:
            fh.write(text)
            tmp = Path(fh.name)
        tmp.replace(args.out)
    print(text, end="")
    return 0 if drills_ok(report) else 1


if __name__ == "__main__":
    raise SystemExit(main())
