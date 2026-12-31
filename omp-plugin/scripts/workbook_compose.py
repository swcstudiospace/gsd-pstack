#!/usr/bin/env python3
"""Workbook composition for Core (Core 40 F29, stdlib only).

A *workbook* is the playbook a registered tool runs by: the first
``verification.playbooks[]`` path of its registry entry. Composition
takes two (or more) workbooks and produces ONE gated run over them:

1. every workbook must resolve to a registered tool whose playbook
   file exists;
2. every leg's contract is validated through the F27 contract registry
   (``contract_registry.py``) -- a broken contract refuses the
   composition and NO run record is created;
3. the composed plan (ordered legs, each with the sha256 of its
   playbook AND of its entry point -- the executable a leg will run is
   digest-bound exactly like its playbook, F-29) is recorded as a
   single run record created through ``run_record.create_run`` --
   the runner stays the single writer of run records; this module
   never writes a record file itself. The one exception is rollback:
   if persisting the composition fails, the just-created planned
   record is removed again, so a failed compose leaves NO record
   standing (F-18/F-33).

Standing dispositions (review rounds 1-6): if persisting the
composition fails, the just-created planned record is rolled back
-- a failed compose leaves NO record standing, so a composition-less
record can never be dispatched under a composed run's id. Each leg
persists BOTH its playbook sha256 and its entry_point sha256.

The composed run starts in state ``planned`` with tool
``workbook-compose``; the runner dispatches it like any other run and
the legs execute in plan order. The persisted per-leg digests are the
binding the dispatch seam re-verifies against the playbook bytes
before executing a leg; that re-verification lives in the runner,
this module's contract is that the digests are in the record. ``--plan-only`` prints the plan and
creates nothing (the dry-run leg of the exercise).

Usage:
    workbook_compose.py compose WB [WB ...] [--repo DIR]
        [--runs-dir DIR] [--run-id ID] [--plan-only]
    workbook_compose.py --self-test

Exit codes: 0 composed (or plan printed), 1 refused (unknown workbook
or broken contract), 2 usage.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import contract_registry  # noqa: E402
import run_record  # noqa: E402
import tool_registry  # noqa: E402

COMPOSE_TOOL = "workbook-compose"


class ComposeError(ValueError):
    """The composition was refused; no run record was created."""


def resolve_workbook(registry: dict[str, Any], name: str) -> dict[str, Any]:
    """Resolve a workbook name to {tool, playbook} from the registry."""
    tools = tool_registry.tools_by_name(registry)
    tool = tools.get(name)
    if tool is None:
        raise ComposeError(f"unknown workbook: {name!r} is not a registered tool")
    playbooks = (tool.get("verification") or {}).get("playbooks") or []
    if not isinstance(playbooks, list) or not all(isinstance(x, str) for x in playbooks):
        raise ComposeError(f"workbook {name!r}: playbooks must be a list of strings")
    if not playbooks:
        raise ComposeError(f"workbook {name!r} declares no playbook")
    return {"tool": name, "playbook": playbooks[0]}


def build_plan(
    repo: Path,
    registry: dict[str, Any],
    names: list[str],
    surfaces: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the composed plan; raises ComposeError on any refusal.

    Every leg's own contract must validate ``ok`` -- a broken OR
    unverifiable contract refuses the composition (a gated run is only
    as strong as its least-verified leg). Non-core legs therefore need
    a surfaces snapshot (``surfaces``) to compose at all.
    """
    if len(names) < 2:
        raise ComposeError("composition needs at least two workbooks")
    if len(set(names)) != len(names):
        raise ComposeError("a workbook may appear only once in a composition")
    try:
        contracts = contract_registry.contracts_from_registry(registry)
    except contract_registry.ContractError as exc:
        raise ComposeError(f"cannot derive contracts from the registry: {exc}") from exc
    registered = {str(tool["name"]) for tool in registry.get("tools", [])}
    legs: list[dict[str, Any]] = []
    for order, name in enumerate(names, 1):
        leg = resolve_workbook(registry, name)
        if not contract_registry._confined_file(repo, leg["playbook"]):
            raise ComposeError(f"playbook does not resolve inside the repo: {leg['playbook']}")
        # Resolve once (fragment stripped, symlinks followed) and read
        # exactly the resolved path the confinement check approved.
        playbook_path = (repo / leg["playbook"].split("#")[0]).resolve()
        if not playbook_path.is_relative_to(repo.resolve()):
            raise ComposeError(f"playbook escapes the repo: {leg['playbook']}")
        matches = [c for c in contracts if c["tool"] == name]
        if len(matches) != 1:
            raise ComposeError(f"expected exactly one contract for {name!r}, found {len(matches)}")
        verdict = contract_registry.validate_all(repo, matches, surfaces or {}, {name}, registered)
        row = verdict["contracts"][0]
        if row["verdict"] != "ok":
            detail = "; ".join(row["defects"]) or f"verdict {row['verdict']}"
            raise ComposeError(f"contract for {name!r} is not validated ok: {detail}")
        try:
            digest = hashlib.sha256(playbook_path.read_bytes()).hexdigest()
        except OSError as exc:
            raise ComposeError(f"cannot read playbook {leg['playbook']}: {exc}") from exc
        entry_ref = matches[0].get("entry_point")
        entry_sha: str | None = None
        if entry_ref:
            entry_path = (repo / str(entry_ref).split("#")[0]).resolve()
            if not entry_path.is_relative_to(repo.resolve()) or not entry_path.is_file():
                raise ComposeError(f"entry_point does not resolve inside the repo: {entry_ref}")
            try:
                entry_sha = hashlib.sha256(entry_path.read_bytes()).hexdigest()
            except OSError as exc:
                raise ComposeError(f"cannot read entry_point {entry_ref}: {exc}") from exc
        legs.append(
            {
                **leg,
                "order": order,
                "playbook_sha256": digest,
                "entry_point": entry_ref,
                "entry_point_sha256": entry_sha,
            }
        )
    return {"tool": COMPOSE_TOOL, "legs": legs, "workbooks": list(names)}


def compose(
    repo: Path,
    names: list[str],
    runs_dir: Any = None,
    run_id: str | None = None,
    plan_only: bool = False,
    surfaces: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compose the workbooks into one gated run record (unless plan_only).

    The composed plan -- legs in order, each with its playbook sha256 --
    is persisted into the run record itself (through ``save_run``, the
    sanctioned write API), so a later dispatch is bound to the exact
    playbook contents that passed the contract gate.
    """
    registry = tool_registry.load_registry(tool_registry.default_registry_path(repo))
    plan = build_plan(repo, registry, names, surfaces)
    if plan_only:
        return {**plan, "run_id": None, "state": "plan-only"}
    if run_id is None:
        raise ComposeError("compose requires --run-id (create-before-work naming)")
    selection = {
        "mode": "explicit",
        "rationale": "F29 composition of " + " + ".join(names),
    }
    target_dir = runs_dir if runs_dir is not None else repo / ".gsd" / "runs"
    record = run_record.create_run(
        target_dir,
        run_id=run_id,
        tool=COMPOSE_TOOL,
        selection=selection,
    )
    record["composition"] = {"legs": plan["legs"], "workbooks": plan["workbooks"]}
    try:
        record = run_record.save_run(record, target_dir)
    except (OSError, run_record.RunRecordError) as exc:
        # Roll back (F-18/F-33): a compose that could not persist its
        # composition must not leave a planned record standing -- a
        # later dispatcher would find a composition-less record under
        # the composed run's id. Removing the file this call just
        # created is the only record-file write this module performs.
        with contextlib.suppress(OSError):
            run_record.run_path(target_dir, run_id).unlink()
        if run_record.run_path(target_dir, run_id).exists():
            raise ComposeError(
                f"run {run_id}: its composition could not be persisted ({exc}) AND the "
                "rollback failed -- a composition-less planned record STANDS at "
                f"{run_record.run_path(target_dir, run_id)} and must not be dispatched"
            ) from exc
        raise ComposeError(
            f"run {run_id}: its composition could not be persisted ({exc}); "
            "the planned record was rolled back and no record stands"
        ) from exc
    return {**plan, "run_id": record["run_id"], "state": record["state"]}


def _local_fixture_tool() -> dict[str, Any]:
    """One schema-complete registry tool row, local to this module.

    Deliberately NOT built on another module's private fixture
    registry: the compose self-test must not couple itself to that
    shape (PR #313 finding F-20).
    """
    return {
        "name": "fixture-tool",
        "kind": "task",
        "suite_entry": "fixture-entry",
        "workflow": "fixture workflow",
        "subagent": "single worker",
        "skills": [],
        "cues": [[r"\bfixture\b", 2, "capability"]],
        "verification": {
            "playbooks": [],
            "artefacts": [],
            "done_check": "fixture done",
            "ww_task": None,
        },
        "termination": "fixture terminates",
        "failure": "fixture parks",
        "coverage": "covered",
        "entry_point": {"type": "code", "ref": "omp-plugin/scripts/a.py"},
        "state_dir": ".gsd/fixture-tool",
    }


def _fixture_repo(repo: Path) -> None:
    import copy

    scripts = repo / "omp-plugin/scripts"
    scripts.mkdir(parents=True)
    playbooks = repo / "playbooks"
    playbooks.mkdir()
    (playbooks / "a.md").write_text("# workbook a\n", encoding="utf-8")
    (playbooks / "b.md").write_text("# workbook b\n", encoding="utf-8")
    (scripts / "a.py").write_text("# a\n", encoding="utf-8")
    (scripts / "b.py").write_text("# b\n", encoding="utf-8")
    template = _local_fixture_tool()

    def tool(name: str, entry: str, playbook: str) -> dict[str, Any]:
        row: dict[str, Any] = copy.deepcopy(template)
        row["name"] = name
        row["suite_entry"] = name
        row["cues"] = [[rf"\b{name}\b", 2, "capability"]]
        row["entry_point"] = {"ref": entry, "type": "code"}
        row["state_dir"] = f".gsd/{name}"
        row["verification"]["playbooks"] = [playbook]
        return row

    registry: dict[str, Any] = {
        "registry_version": 1,
        "cue_namespace": {
            "version": 1,
            "governed_by": "fixture",
            "families": {"capability": {"description": "fixture cues", "weights": [2, 3, 4, 5]}},
        },
        "programme": "fixture",
        "tools": [],
    }
    swarm = tool("wb-swarm", "omp-plugin/scripts/a.py", "playbooks/a.md")
    swarm["kind"] = "swarm"
    registry["tools"] = [
        tool("wb-a", "omp-plugin/scripts/a.py", "playbooks/a.md"),
        tool("wb-b", "omp-plugin/scripts/b.py", "playbooks/b.md"),
        tool("wb-broken", "omp-plugin/scripts/nope.py", "playbooks/a.md"),
        swarm,
    ]
    reg_dir = repo / "omp-plugin/registry"
    reg_dir.mkdir(parents=True)
    (reg_dir / "tools.json").write_text(json.dumps(registry), encoding="utf-8")


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        _fixture_repo(repo)
        runs_dir = repo / "runs"
        plan = compose(repo, ["wb-a", "wb-b"], runs_dir=runs_dir, run_id="run-compose-1")
        expect(plan["state"] == "planned" and plan["run_id"] == "run-compose-1", "composed run created planned")
        expect(
            [leg["tool"] for leg in plan["legs"]] == ["wb-a", "wb-b"]
            and [leg["order"] for leg in plan["legs"]] == [1, 2],
            "legs keep the requested order",
        )
        expect(
            all(len(leg["playbook_sha256"]) == 64 for leg in plan["legs"]),
            "each leg carries its playbook sha256",
        )
        expect(
            all(len(leg["entry_point_sha256"] or "") == 64 for leg in plan["legs"]),
            "each leg carries its entry_point sha256",
        )
        real_save = run_record.save_run

        def _boom(record: dict[str, Any], runs_dir: Any = None) -> dict[str, Any]:
            raise run_record.RunRecordError("simulated save failure")

        run_record.save_run = _boom  # type: ignore[assignment]
        try:
            compose(repo, ["wb-a", "wb-b"], runs_dir=runs_dir, run_id="run-compose-orphan")
            expect(False, "a save failure refuses the compose")
        except ComposeError:
            expect(
                len(run_record.list_runs(runs_dir)) == 1,
                "a save failure rolls the planned record back (no orphan stands)",
            )
        finally:
            run_record.save_run = real_save
        records = run_record.list_runs(runs_dir)
        expect(
            len(records) == 1 and records[0]["tool"] == COMPOSE_TOOL,
            "exactly one run record exists for the composition",
        )
        expect(
            records[0].get("composition", {}).get("legs") == plan["legs"],
            "the run record itself carries the legs and playbook digests",
        )
        dry = compose(repo, ["wb-b", "wb-a"], runs_dir=runs_dir, plan_only=True)
        expect(dry["run_id"] is None and len(run_record.list_runs(runs_dir)) == 1, "plan-only creates no record")
        for bad, label in (
            (["wb-a", "wb-broken"], "broken contract refuses the composition"),
            (["wb-a", "wb-a"], "a repeated workbook is refused"),
            (["wb-a", "wb-swarm"], "an unverifiable (swarm, no snapshot) leg is refused"),
            (["wb-a", "ghost"], "an unknown workbook is refused"),
            (["wb-a"], "a single workbook is not a composition"),
        ):
            try:
                compose(repo, bad, runs_dir=runs_dir, run_id="run-compose-x")
                expect(False, label)
            except ComposeError:
                expect(len(run_record.list_runs(runs_dir)) == 1, label)
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_compose = sub.add_parser("compose", help="compose workbooks into one gated run")
    p_compose.add_argument("workbooks", nargs="+")
    p_compose.add_argument("--repo", type=Path, default=Path("."))
    p_compose.add_argument("--runs-dir", type=Path, default=None)
    p_compose.add_argument("--run-id", default=None)
    p_compose.add_argument("--plan-only", action="store_true")
    p_compose.add_argument("--surfaces", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "compose":
        try:
            surfaces = contract_registry.load_surfaces(args.surfaces) if args.surfaces is not None else None
            plan = compose(
                args.repo,
                args.workbooks,
                runs_dir=args.runs_dir,
                run_id=args.run_id,
                plan_only=args.plan_only,
                surfaces=surfaces,
            )
        except (ComposeError, run_record.RunRecordError, OSError, ValueError) as exc:
            print(f"compose refused: {exc}")
            return 1
        print(json.dumps(plan, indent=2))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
