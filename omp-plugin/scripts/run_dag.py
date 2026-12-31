#!/usr/bin/env python3
"""Multi-run dependency DAG for Core (Core 40 F34, stdlib only).

Runs sometimes may not start until another run's verdict exists: the
dependent run *waits on the verdict*. This module keeps the dependency
declarations for a run store and answers the scheduling question.

Data shape (named first)
------------------------
Declarations live in one file beside the run store (never inside a run
record -- the runner stays the single writer of records)::

    <state-dir>/run-deps.json
    {"deps": [{"run": RUN_ID, "depends_on": [RUN_ID, ...]}, ...]}

Scheduling verdict for a run::

    {"run", "status": "ready"|"waiting"|"blocked-failed"|"unknown-run",
     "prerequisites": [{"run", "state", "satisfied"}]}

* ``ready``          -- every prerequisite is ``done`` (its verdict
                        exists and the run completed).
* ``waiting``        -- at least one prerequisite is still ``planned``
                        or ``running``: the dependent run waits.
* ``blocked-failed`` -- at least one prerequisite is ``failed``: the
                        dependent must not start on a failed verdict.
* A prerequisite with no record is ``waiting`` with state ``missing``
  (declared ahead of creation is legal; the verdict cannot exist yet).

Declarations refuse cycles (including self-dependency): the graph is a
DAG by construction, checked on every declare. ``check`` is read-only;
only ``declare`` writes, and only the deps file.

Usage:
    run_dag.py declare --state-dir DIR --run ID --depends-on ID [--depends-on ID]
    run_dag.py check   --state-dir DIR --run ID
    run_dag.py --self-test

``--state-dir`` holds both ``run-deps.json`` and (by default) the run
records; ``--runs-dir`` overrides the record location. Exit codes:
check 0 ready, 1 waiting/blocked/unknown; declare 0 ok, 1 refused;
2 usage.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402
import run_record  # noqa: E402

DEPS_NAME = "run-deps.json"
SATISFYING = "done"


class DagError(ValueError):
    """The declaration was refused."""


def _deps_path(state_dir: Path) -> Path:
    return state_dir / DEPS_NAME


def load_deps(state_dir: Path) -> dict[str, list[str]]:
    path = _deps_path(state_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DagError(f"cannot read deps file {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("deps"), list):
        raise DagError(f"deps file is malformed (expected {{deps: [...]}}): {path}")
    deps: dict[str, list[str]] = {}
    for row in data["deps"]:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("run"), str)
            or not isinstance(row.get("depends_on"), list)
        ):
            raise DagError(f"deps row is malformed: {row!r}")
        deps[row["run"]] = [str(x) for x in row["depends_on"]]
    return deps


def _save_deps(state_dir: Path, deps: dict[str, list[str]]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    rows = [{"run": run, "depends_on": deps[run]} for run in sorted(deps)]
    fsio.atomic_write(_deps_path(state_dir), json.dumps({"deps": rows}, indent=2, sort_keys=True) + "\n")


def _reaches(deps: dict[str, list[str]], start: str, target: str) -> bool:
    stack, seen = [start], set()
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(deps.get(node, []))
    return False


def declare(state_dir: Path, run: str, depends_on: list[str]) -> dict[str, Any]:
    """Declare (replace) one run's prerequisites; refuses cycles.

    The load-check-save cycle holds the deps file's flock throughout,
    so two concurrent declares cannot lose each other's updates.
    """
    if run in depends_on:
        raise DagError(f"a run cannot depend on itself: {run}")
    state_dir.mkdir(parents=True, exist_ok=True)
    with fsio.locked(_deps_path(state_dir).with_suffix(".lock")):
        deps = load_deps(state_dir)
        merged = sorted(set(depends_on))
        trial = {**deps, run: merged}
        for prereq in merged:
            if _reaches(trial, prereq, run):
                raise DagError(f"dependency cycle: {run} -> {prereq} reaches back to {run}")
        deps[run] = merged
        _save_deps(state_dir, deps)
    return {"run": run, "depends_on": merged}


def check(state_dir: Path, runs_dir: Any, run: str) -> dict[str, Any]:
    """The scheduling verdict for one run against the live record store."""
    deps = load_deps(state_dir)
    records = {r["run_id"]: r for r in run_record.list_runs(runs_dir)}
    if run not in records and run not in deps:
        return {"run": run, "status": "unknown-run", "prerequisites": []}
    prerequisites: list[dict[str, Any]] = []
    status = "ready"
    for prereq in deps.get(run, []):
        record = records.get(prereq)
        state = record["state"] if record else "missing"
        satisfied = state == SATISFYING
        prerequisites.append({"run": prereq, "state": state, "satisfied": satisfied})
        if state == "failed" or (record is not None and state not in run_record.STATES):
            # A failed verdict blocks; so does a state this store does
            # not know -- it is not a verdict the dependent may start on.
            status = "blocked-failed"
        elif not satisfied and status != "blocked-failed":
            status = "waiting"
    return {"run": run, "status": status, "prerequisites": prerequisites}


def _fixture_run(runs_dir: Path, run_id: str, state: str) -> None:
    record = run_record.create_run(
        runs_dir, run_id=run_id, tool="fixture", selection={"mode": "explicit", "rationale": "dag fixture"}
    )
    if state != "planned":
        record["state"] = state
        run_record.save_run(record, runs_dir)


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        state_dir = Path(tmp)
        runs_dir = state_dir / "runs"
        _fixture_run(runs_dir, "run-pre", "running")
        _fixture_run(runs_dir, "run-dep", "planned")
        declare(state_dir, "run-dep", ["run-pre"])
        verdict = check(state_dir, runs_dir, "run-dep")
        expect(
            verdict["status"] == "waiting" and verdict["prerequisites"][0]["state"] == "running",
            "dependent waits while the prerequisite has no verdict",
        )
        _fixture_run_state = run_record.load_run(runs_dir, "run-pre")
        _fixture_run_state["state"] = "done"
        run_record.save_run(_fixture_run_state, runs_dir)
        expect(
            check(state_dir, runs_dir, "run-dep")["status"] == "ready",
            "dependent is ready once the prerequisite is done",
        )
        _fixture_run(runs_dir, "run-fail", "failed")
        _fixture_run(runs_dir, "run-dep2", "planned")
        declare(state_dir, "run-dep2", ["run-fail"])
        expect(
            check(state_dir, runs_dir, "run-dep2")["status"] == "blocked-failed",
            "a failed prerequisite blocks, it does not merely wait",
        )
        declare(state_dir, "run-dep3", ["run-ghost"])
        expect(
            check(state_dir, runs_dir, "run-dep3")["prerequisites"][0]["state"] == "missing",
            "a missing prerequisite waits (declared ahead of creation)",
        )
        try:
            declare(state_dir, "run-pre", ["run-dep"])
            expect(False, "a cycle is refused at declare time")
        except DagError:
            expect(True, "a cycle is refused at declare time")
        try:
            declare(state_dir, "run-pre", ["run-pre"])
            expect(False, "self-dependency is refused")
        except DagError:
            expect(True, "self-dependency is refused")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_dec = sub.add_parser("declare", help="declare a run's prerequisites")
    p_dec.add_argument("--state-dir", type=Path, required=True)
    p_dec.add_argument("--runs-dir", type=Path, default=None)
    p_dec.add_argument("--run", required=True)
    p_dec.add_argument("--depends-on", action="append", required=True)
    p_chk = sub.add_parser("check", help="scheduling verdict for one run")
    p_chk.add_argument("--state-dir", type=Path, required=True)
    p_chk.add_argument("--runs-dir", type=Path, default=None)
    p_chk.add_argument("--run", required=True)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command in ("declare", "check"):
        runs_dir = args.runs_dir if args.runs_dir is not None else args.state_dir / "runs"
        try:
            if args.command == "declare":
                result = declare(args.state_dir, args.run, args.depends_on)
                print(json.dumps(result, indent=2))
                return 0
            result = check(args.state_dir, runs_dir, args.run)
        except DagError as exc:
            print(f"refused: {exc}")
            return 1
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "ready" else 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
