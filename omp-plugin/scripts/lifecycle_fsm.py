#!/usr/bin/env python3
"""FSM-verified lifecycle transitions for Core runs (Core 40 F22).

The Core runner (runner.py) gates every run-record transition through
its TRANSITIONS table: selected -> running -> verifying -> done, with
blocked, failed and parked-hitl reachable as the table declares, and
done/blocked/failed terminal. This module makes that table a verified,
versioned contract.

Canonical table
    STATES, TERMINAL and TRANSITIONS below mirror runner.py exactly.
    table_digest() is the sha256 of the canonical JSON encoding of
    the table; TABLE_VERSION plus the digest pin a table revision.
    check_drift() compares the canonical table against the live runner
    module and reports any divergence -- the mirror may never silently
    disagree with the code it describes.

Transition exercise
    exercise() walks fixture runs (runner._fixture_registry) through
    paths that cover EVERY declared edge, driving each transition
    through runner.transition with the table pin in the transition
    note, then attempts a set of illegal transitions and proves each
    is refused with the record byte-identical afterwards. The
    returned log is the transition test log: per run, the edges
    exercised and the table version pinned; per illegal attempt, the
    refusal and the unchanged-record proof.

Pinning
    Every transition this module drives carries the pin
    "[lifecycle-table v<VERSION> <digest12>]" in the record's
    transition note (lifecycle_events.drive_transition, F31, does the
    same), so each run's history is pinned to the exact table
    revision that authorised it.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 verification failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runner  # noqa: E402

TABLE_VERSION = "1"

STATES = (
    "selected",
    "running",
    "verifying",
    "parked-hitl",
    "done",
    "blocked",
    "failed",
)

TERMINAL = ("done", "blocked", "failed")

TRANSITIONS = {
    "selected": ("running", "blocked", "failed", "parked-hitl"),
    "running": ("verifying", "blocked", "failed", "parked-hitl"),
    "verifying": ("done", "running", "blocked", "failed"),
    "parked-hitl": ("running", "blocked", "failed"),
    "done": (),
    "blocked": (),
    "failed": (),
}

FIXTURE_LEG = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"
FIXTURE_VERDICT = {
    "leg": FIXTURE_LEG,
    "result": "pass",
    "checks": [
        {"name": "fixture-check", "evidence": {"command": "true", "exit_code": 0}}
    ],
}


def canonical_table() -> dict[str, Any]:
    """The transition table as a plain, JSON-ready dict."""
    return {
        "version": TABLE_VERSION,
        "states": list(STATES),
        "terminal": sorted(TERMINAL),
        "transitions": {state: sorted(targets) for state, targets in TRANSITIONS.items()},
    }


def table_digest(table: dict[str, Any] | None = None) -> str:
    """sha256 of the canonical JSON encoding of the table."""
    payload = json.dumps(table or canonical_table(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def pin_note(base: str = "") -> str:
    """A transition note carrying the table pin."""
    pin = f"[lifecycle-table v{TABLE_VERSION} {table_digest()[:12]}]"
    return f"{base} {pin}".strip()


def check_drift() -> list[str]:
    """Divergences between this canonical table and the live runner."""
    drift: list[str] = []
    live = {state: tuple(targets) for state, targets in runner.TRANSITIONS.items()}
    if live != TRANSITIONS:
        drift.append(f"TRANSITIONS diverge: canonical {TRANSITIONS} vs runner {live}")
    if tuple(runner.TERMINAL) != TERMINAL:
        drift.append(f"TERMINAL diverges: canonical {TERMINAL} vs runner {tuple(runner.TERMINAL)}")
    if set(STATES) != set(runner.TRANSITIONS):
        drift.append("STATES diverge from the runner table's state set")
    return drift


def declared_edges() -> list[tuple[str, str]]:
    """Every (from, to) edge the table declares, sorted."""
    return sorted(
        (state, target) for state, targets in TRANSITIONS.items() for target in targets
    )


def _drive(repo: Path, registry: dict[str, Any], run_id: str, to: str, verdict: dict[str, Any] | None = None) -> None:
    runner.transition(repo, registry, run_id, to, verdict=verdict, note=pin_note())


def exercise(repo: Path, registry: dict[str, Any]) -> dict[str, Any]:
    """Exercise every declared edge + illegal attempts on fixture runs.

    ``repo`` is a scratch repo (the caller owns it); ``registry`` is
    the runner's fixture registry. Returns the transition test log.
    """
    # Post-dispatch target paths; together they cover all 15 edges.
    paths = [
        ("A", ["running", "verifying", "done"]),
        ("B", ["blocked"]),
        ("C", ["failed"]),
        ("D", ["parked-hitl", "running", "blocked"]),
        ("E", ["running", "failed"]),
        ("F", ["running", "parked-hitl", "failed"]),
        ("G", ["running", "verifying", "running", "verifying", "blocked"]),
        ("H", ["running", "verifying", "failed"]),
        ("I", ["parked-hitl", "blocked"]),
    ]
    runs_log: list[dict[str, Any]] = []
    covered: set[tuple[str, str]] = set()
    for label, targets in paths:
        code, out = runner.dispatch(repo, registry, prompt=f"alpha fix path {label}")
        if "work_order" not in out:
            raise RuntimeError(f"path {label}: dispatch refused: {out}")
        run_id = out["work_order"]["run_id"]
        for to in targets:
            _drive(repo, registry, run_id, to, verdict=FIXTURE_VERDICT if to == "done" else None)
        record, _ = runner.find_run(repo, run_id)
        edges = [
            (t["from"], t["to"]) for t in record["transitions"] if t["from"] is not None
        ]
        covered.update(edges)
        runs_log.append(
            {
                "run_id": run_id,
                "path": label,
                "final_status": record["status"],
                "edges": [list(edge) for edge in edges],
                "table_version": TABLE_VERSION,
                "table_digest": table_digest(),
            }
        )

    # Illegal attempts: each must be refused and leave the record
    # byte-identical. One live run is driven part-way for the mid-state
    # attempts; terminal-state attempts reuse finished runs above.
    illegal: list[dict[str, Any]] = []
    code, out = runner.dispatch(repo, registry, prompt="alpha fix illegal probe")
    probe = out["work_order"]["run_id"]

    def attempt(run_id: str, to: str) -> None:
        record, path = runner.find_run(repo, run_id)
        before = path.read_bytes()
        frm = record["status"]
        refused = False
        error = ""
        try:
            runner.transition(repo, registry, run_id, to, note=pin_note())
        except (runner.GateRefused, runner.RunnerError) as exc:
            refused = True
            error = str(exc)
        after = path.read_bytes()
        illegal.append(
            {
                "run_id": run_id,
                "from": frm,
                "to": to,
                "refused": refused,
                "error": error,
                "record_unchanged": before == after,
            }
        )

    attempt(probe, "verifying")   # selected -> verifying: not declared
    attempt(probe, "done")        # selected -> done: not declared
    _drive(repo, registry, probe, "running")
    attempt(probe, "done")        # running -> done: must pass verifying
    attempt(probe, "selected")    # running -> selected: no backward edge
    _drive(repo, registry, probe, "verifying")
    attempt(probe, "parked-hitl")  # verifying -> parked-hitl: not declared
    _drive(repo, registry, probe, "done", verdict=FIXTURE_VERDICT)
    attempt(probe, "running")     # done is terminal
    attempt(runs_log[1]["run_id"], "running")  # blocked is terminal
    attempt(runs_log[2]["run_id"], "failed")   # failed is terminal

    declared = declared_edges()
    log: dict[str, Any] = {
        "table_version": TABLE_VERSION,
        "table_digest": table_digest(),
        "drift": check_drift(),
        "runs": runs_log,
        "edges_declared": [list(edge) for edge in declared],
        "edges_covered": [list(edge) for edge in sorted(covered)],
        "edges_missing": [list(edge) for edge in declared if edge not in covered],
        "illegal_attempts": illegal,
    }
    log["ok"] = (
        not log["drift"]
        and not log["edges_missing"]
        and all(a["refused"] and a["record_unchanged"] for a in illegal)
        and all(run["final_status"] in TERMINAL for run in runs_log)
    )
    return log


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    expect(not check_drift(), "canonical table matches runner.TRANSITIONS")
    expect(len(declared_edges()) == 15, "table declares 15 edges")
    registry = runner._fixture_registry()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        log = exercise(repo, registry)
    expect(not log["edges_missing"], "every declared edge exercised")
    expect(
        all(a["refused"] for a in log["illegal_attempts"]),
        "every illegal transition refused",
    )
    expect(
        all(a["record_unchanged"] for a in log["illegal_attempts"]),
        "refusals leave records byte-identical",
    )
    expect(log["ok"], "exercise log ok")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_exercise = sub.add_parser("exercise", help="run the transition exercise on a scratch repo")
    p_exercise.add_argument("--out", type=Path, default=None, help="write the log JSON here")
    sub.add_parser("digest", help="print the table version + digest")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "digest":
        print(json.dumps({"table_version": TABLE_VERSION, "table_digest": table_digest()}))
        return 0
    if args.command == "exercise":
        registry = runner._fixture_registry()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
            playbooks.mkdir(parents=True)
            (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
            log = exercise(repo, registry)
        text = json.dumps(log, indent=2)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0 if log["ok"] else 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
