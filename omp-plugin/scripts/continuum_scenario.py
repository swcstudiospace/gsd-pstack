#!/usr/bin/env python3
"""Continuum conformance + proof driver for the Core adapter (Wave 3).

Drives real runner calls (dispatch / transition / verdict gate) against
scratch target repos, mirrored through continuum_adapter onto the live
ledger + flow, under two fresh graphs:

  w3-core-conf-<runid>   the four conformance nodes, named exactly
                         <graph>/guard, <graph>/holds, <graph>/block,
                         <graph>/repropose
  w3-core-proof-<runid>  at least three real runs driven to landed
                         (straight-through, blocked->resumed,
                         parked->approved) plus one node left gated
                         and one left held, so the board shows
                         waiting-in-place.

Every event and every refusal (with its why) is recorded in the drive
log. Usage:

    continuum_scenario.py <conf-log.json> <proof-log.json>

The logs are written by this script to the paths given; the caller
copies them into the programme record. Exit code 0 only when every
expectation in both graphs held.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, cast

HERE = Path(__file__).resolve().parent


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load("continuum_scenario_runner", HERE / "runner.py")
adapter = _load("continuum_scenario_adapter", HERE / "continuum_adapter.py")

FIXTURE = runner._fixture_registry()
FIX_LEG = "plugins/pstack/skills/poteto-mode/playbooks/fix.md"
BUILD_LEG = "plugins/pstack/skills/poteto-mode/playbooks/build.md"
GOOD_VERDICT = {
    "leg": FIX_LEG,
    "result": "pass",
    "checks": [{"name": "tests", "evidence": {"command": "python3 -m unittest tests.test_runner", "exit_code": 0}}],
}
BUILD_VERDICT = {
    "leg": BUILD_LEG,
    "result": "pass",
    "checks": [{"name": "build", "evidence": {"command": "python3 -m py_compile runner.py", "exit_code": 0}}],
}

FAILURES: list[str] = []


def check(cond: bool, label: str) -> None:
    if not cond:
        FAILURES.append(label)
    print(f"{'ok  ' if cond else 'FAIL'} {label}")


def scratch_repo() -> tempfile.TemporaryDirectory[str]:
    tmp = tempfile.TemporaryDirectory()
    repo = Path(tmp.name)
    plays = repo / "plugins/pstack/skills/poteto-mode/playbooks"
    plays.mkdir(parents=True)
    (plays / "fix.md").write_text("# fix\n", encoding="utf-8")
    (plays / "build.md").write_text("# build\n", encoding="utf-8")
    tmp.repo = repo  # type: ignore[attr-defined]
    return tmp


def dispatch_run(repo: Path, tool: str, prompt: str) -> str:
    code, out = runner.dispatch(repo, FIXTURE, prompt=prompt, explicit=tool)
    if code != runner.EXIT_OK:
        raise RuntimeError(f"dispatch {tool} failed: {out}")
    return str(out["work_order"]["run_id"])


def local_record(repo: Path, run_id: str) -> dict[str, Any]:
    record, _ = runner.find_run(repo, run_id)
    return cast("dict[str, Any]", record)


# ---------------------------------------------------------------------------
# Conformance graph
# ---------------------------------------------------------------------------


def conf_scenario(graph: str) -> dict[str, Any]:
    os.environ["CONTINUUM_GRAPH"] = graph
    log: dict[str, Any] = {"graph": graph, "nodes": {}}
    tmp = scratch_repo()
    repo = tmp.repo  # type: ignore[attr-defined]
    with tmp:
        # ---- guard: the LAND evidence guard + landed-final -------------
        node = f"{graph}/guard"
        entries: list[dict[str, Any]] = []
        run_id = dispatch_run(repo, "alpha-fix", "alpha fix the guard node")
        entries.append(
            {
                "step": "dispatch",
                "run_id": run_id,
                "mirror": adapter.mirror_dispatch(local_record(repo, run_id), repo=repo, node_id=node),
            }
        )
        runner.transition(repo, FIXTURE, run_id, "running")
        entries.append(
            {
                "event": "ACTIVATE",
                "mirror": adapter.mirror_transition(
                    "selected", "running", record=local_record(repo, run_id), repo=repo, node_id=node
                ),
            }
        )
        for label, ref in (
            ("LAND empty-ref", ""),
            ("LAND fabricated-ref", f"ledger://receipts/rcpt-{graph}-fabricated"),
        ):
            result = adapter.drive_event(node, {"type": "LAND", "evidenceRef": ref}, title=f"core run {run_id}")
            entries.append({"event": label, "evidenceRef": ref, "result": result})
            check(result.get("refused") is True, f"guard: {label} refused")
        runner.transition(repo, FIXTURE, run_id, "verifying")
        entries.append(
            {
                "event": "verifying",
                "mirror": adapter.mirror_transition(
                    "running", "verifying", record=local_record(repo, run_id), repo=repo, node_id=node
                ),
            }
        )
        check(
            entries[-1]["mirror"].get("noop") is True
            and entries[-1]["mirror"].get("why") == "verification is inside active",
            "guard: verifying is a no-op inside active",
        )
        runner.transition(repo, FIXTURE, run_id, "done", verdict=GOOD_VERDICT)
        entries.append(
            {
                "event": "LAND (verdict)",
                "mirror": adapter.mirror_transition(
                    "verifying",
                    "done",
                    verdict=GOOD_VERDICT,
                    record=local_record(repo, run_id),
                    repo=repo,
                    node_id=node,
                ),
            }
        )
        check(entries[-1]["mirror"].get("mirrored") is True, "guard: verdict LAND mirrored")
        for event in ("ACTIVATE", "RESUME"):
            result = adapter.drive_event(node, {"type": event}, title=f"core run {run_id}")
            entries.append({"event": f"{event} post-land", "result": result})
            check(result.get("refused") is True, f"guard: {event} post-land refused")
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "guard: final state landed")
        log["nodes"]["guard"] = {"node": node, "run_id": run_id, "drive": entries}

        # ---- holds: gate -> hold -> resume-to-gate -> approve -> land --
        node = f"{graph}/holds"
        entries = []
        code, out = runner.dispatch(repo, FIXTURE, prompt="alpha fix and beta build together")
        check(
            code == runner.EXIT_BLOCKED and out["hitl"]["reason"] == "ambiguous-selection",
            "holds: ambiguous dispatch parks in the runner",
        )
        selection = out["selection"]
        question = out["hitl"]["question"]
        entries.append(
            {
                "step": "runner parked selection (no run record is "
                "minted for a parked selection, so the node "
                "is driven from the selection data the "
                "parking path produces, via mirror_park)",
                "selection_mode": selection["mode"],
                "question": question,
            }
        )
        # mirror_park drives ACTIVATE (dispatch attempt begins) then GATE
        # (the ambiguity parks it) — the kernel sequence for this node.
        entries.append(
            {
                "event": "ACTIVATE+GATE via mirror_park",
                "mirror": adapter.mirror_park(selection, question, repo=repo, node_id=node),
            }
        )
        state = adapter.node_state(node)
        check(state.get("state") == "gated", "holds: gated after park")
        result = adapter.drive_event(node, {"type": "HOLD", "reason": "parked question escalated"})
        entries.append({"event": "HOLD", "result": result})
        check(result.get("mirrored") is True, "holds: HOLD mirrored")
        result = adapter.drive_event(node, {"type": "RESUME"})
        entries.append({"event": "RESUME", "result": result})
        state = adapter.node_state(node)
        check(state.get("state") == "gated", "holds: RESUME returns to gated (recorded origin), question intact")
        check(state.get("gate_question") == question, "holds: gate question preserved through the hold")
        result = adapter.drive_event(node, {"type": "GATE_APPROVE", "note": "selection resolved: alpha-fix"})
        entries.append({"event": "GATE_APPROVE", "result": result})
        state = adapter.node_state(node)
        check(state.get("state") == "active", "holds: active after GATE_APPROVE")
        # The resolved run now executes for real and lands the node.
        run_id = dispatch_run(repo, "alpha-fix", "alpha fix the held selection")
        runner.transition(repo, FIXTURE, run_id, "running")
        runner.transition(repo, FIXTURE, run_id, "verifying")
        runner.transition(repo, FIXTURE, run_id, "done", verdict=GOOD_VERDICT)
        entries.append(
            {
                "step": "resolved run executed",
                "run_id": run_id,
                "mirror": adapter.mirror_transition(
                    "verifying",
                    "done",
                    verdict=GOOD_VERDICT,
                    record=local_record(repo, run_id),
                    repo=repo,
                    node_id=node,
                ),
            }
        )
        check(entries[-1]["mirror"].get("mirrored") is True, "holds: LAND mirrored")
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "holds: final state landed")
        log["nodes"]["holds"] = {"node": node, "run_id": run_id, "drive": entries}

        # ---- block: blocked is held, never terminal ---------------------
        node = f"{graph}/block"
        entries = []
        run_id = dispatch_run(repo, "beta-build", "beta build the block node")
        entries.append(
            {
                "step": "dispatch",
                "run_id": run_id,
                "mirror": adapter.mirror_dispatch(local_record(repo, run_id), repo=repo, node_id=node),
            }
        )
        runner.transition(repo, FIXTURE, run_id, "running")
        entries.append(
            {
                "event": "ACTIVATE",
                "mirror": adapter.mirror_transition(
                    "selected", "running", record=local_record(repo, run_id), repo=repo, node_id=node
                ),
            }
        )
        runner.transition(repo, FIXTURE, run_id, "blocked", note="dependency unavailable (scenario block)")
        entries.append(
            {
                "event": "BLOCK",
                "mirror": adapter.mirror_transition(
                    "running",
                    "blocked",
                    record=local_record(repo, run_id),
                    repo=repo,
                    note="dependency unavailable (scenario block)",
                    node_id=node,
                ),
            }
        )
        state = adapter.node_state(node)
        check(
            state.get("state") == "held" and state.get("hold_origin") == "active",
            "block: held with origin active after BLOCK",
        )
        resumed = adapter.resume_blocked_run(repo, run_id, node_id=node)
        entries.append({"step": "adapter.resume_blocked_run", "result": resumed})
        check(
            resumed.get("resumed") is True and resumed.get("continuum_state") == "active",
            "block: RESUME returns the held node to active",
        )
        record_path = local_record(repo, run_id).get("record_path")
        receipt_id = f"rcpt-{graph}-block-resumed"
        seeded = adapter.seed_receipt(
            receipt_id,
            "continuum-scenario",
            "pass",
            f"scenario verification of the resumed run: run record "
            f"{record_path}; block/resume exercise completed on node "
            f"{node} (BLOCK then RESUME to origin active); this receipt "
            f"is the scenario's own verification, not a runner verdict",
            correlation=run_id,
        )
        entries.append({"step": "seed-receipt", "receipt": receipt_id, "result": seeded})
        result = adapter.drive_event(
            node, {"type": "LAND", "evidenceRef": f"ledger://receipts/{receipt_id}"}, title=f"core run {run_id}"
        )
        entries.append({"event": "LAND", "result": result})
        check(result.get("mirrored") is True, "block: LAND mirrored after resume")
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "block: final state landed")
        log["nodes"]["block"] = {"node": node, "run_id": run_id, "drive": entries}

        # ---- repropose: gate reject -> repropose -> re-dispatch ---------
        node = f"{graph}/repropose"
        entries = []
        run_id = dispatch_run(repo, "alpha-fix", "alpha fix the repropose node")
        entries.append(
            {
                "step": "dispatch",
                "run_id": run_id,
                "mirror": adapter.mirror_dispatch(local_record(repo, run_id), repo=repo, node_id=node),
            }
        )
        runner.transition(repo, FIXTURE, run_id, "running")
        entries.append(
            {
                "event": "ACTIVATE",
                "mirror": adapter.mirror_transition(
                    "selected", "running", record=local_record(repo, run_id), repo=repo, node_id=node
                ),
            }
        )
        question = "Which scope should this run cover?"
        entries.append(
            {
                "event": "GATE",
                "mirror": adapter.mirror_park(local_record(repo, run_id), question, repo=repo, node_id=node),
            }
        )
        result = adapter.drive_event(node, {"type": "GATE_REJECT", "reason": "operator rejects the parked question"})
        entries.append({"event": "GATE_REJECT", "result": result})
        state = adapter.node_state(node)
        check(
            state.get("state") == "held" and state.get("hold_origin") == "gated",
            "repropose: held with origin gated after GATE_REJECT",
        )
        result = adapter.drive_event(node, {"type": "REPROPOSE", "note": "scope changed; re-dispatch explicit"})
        entries.append({"event": "REPROPOSE", "result": result})
        state = adapter.node_state(node)
        check(state.get("state") == "proposed", "repropose: back at proposed")
        result = adapter.drive_event(node, {"type": "ACTIVATE"}, title=f"core run {run_id}")
        entries.append({"event": "ACTIVATE (re-dispatch, explicit tool alpha-fix)", "result": result})
        check(result.get("mirrored") is True, "repropose: re-ACTIVATE mirrored")
        # Local record note: the C1 record stayed at `running` throughout
        # the gate/reject/repropose cycle — C1 has no such edges; the
        # continuum is the phase truth (see the lane report).
        runner.transition(repo, FIXTURE, run_id, "verifying")
        runner.transition(repo, FIXTURE, run_id, "done", verdict=GOOD_VERDICT)
        entries.append(
            {
                "event": "LAND (verdict)",
                "mirror": adapter.mirror_transition(
                    "verifying",
                    "done",
                    verdict=GOOD_VERDICT,
                    record=local_record(repo, run_id),
                    repo=repo,
                    node_id=node,
                ),
            }
        )
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "repropose: final state landed")
        log["nodes"]["repropose"] = {"node": node, "run_id": run_id, "drive": entries}
    return log


# ---------------------------------------------------------------------------
# Proof graph
# ---------------------------------------------------------------------------


def proof_scenario(graph: str) -> dict[str, Any]:
    os.environ["CONTINUUM_GRAPH"] = graph
    log: dict[str, Any] = {"graph": graph, "nodes": {}}
    tmp = scratch_repo()
    repo = tmp.repo  # type: ignore[attr-defined]
    with tmp:

        def full_run(
            tool: str, prompt: str, verdict: dict[str, Any], label: str
        ) -> tuple[str, Any, list[dict[str, Any]]]:
            run_id = dispatch_run(repo, tool, prompt)
            record = local_record(repo, run_id)
            node = adapter.node_id_for(tool, run_id)
            entries = [
                {
                    "step": "dispatch",
                    "run_id": run_id,
                    "node": node,
                    "mirror": adapter.mirror_dispatch(record, repo=repo),
                }
            ]
            runner.transition(repo, FIXTURE, run_id, "running")
            entries.append(
                {
                    "event": "ACTIVATE",
                    "mirror": adapter.mirror_transition(
                        "selected", "running", record=local_record(repo, run_id), repo=repo
                    ),
                }
            )
            return run_id, node, entries

        # straight-through
        run_id, node, entries = full_run("alpha-fix", "alpha fix straight through", GOOD_VERDICT, "straight")
        runner.transition(repo, FIXTURE, run_id, "verifying")
        runner.transition(repo, FIXTURE, run_id, "done", verdict=GOOD_VERDICT)
        entries.append(
            {
                "event": "LAND (verdict)",
                "mirror": adapter.mirror_transition(
                    "verifying", "done", verdict=GOOD_VERDICT, record=local_record(repo, run_id), repo=repo
                ),
            }
        )
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "proof straight: landed")
        log["nodes"]["straight"] = {"node": node, "run_id": run_id, "drive": entries}

        # blocked -> resumed -> landed
        run_id, node, entries = full_run("beta-build", "beta build then block", BUILD_VERDICT, "blocked")
        runner.transition(repo, FIXTURE, run_id, "blocked", note="proof block: waiting on a dependency")
        entries.append(
            {
                "event": "BLOCK",
                "mirror": adapter.mirror_transition(
                    "running",
                    "blocked",
                    record=local_record(repo, run_id),
                    repo=repo,
                    note="proof block: waiting on a dependency",
                ),
            }
        )
        resumed = adapter.resume_blocked_run(repo, run_id)
        entries.append({"step": "adapter.resume_blocked_run", "result": resumed})
        check(resumed.get("continuum_state") == "active", "proof blocked: resumed to active")
        entries.append(
            {
                "event": "LAND (verdict after resume)",
                "note": "local C1 record stays blocked (terminal "
                "table); the continuum completes the run "
                "with the tool's verdict evidence",
                "mirror": adapter.mirror_transition(
                    "blocked", "done", verdict=BUILD_VERDICT, record=local_record(repo, run_id), repo=repo
                ),
            }
        )
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "proof blocked: landed after resume")
        log["nodes"]["blocked-resumed"] = {"node": node, "run_id": run_id, "drive": entries}

        # parked -> approved -> landed
        run_id, node, entries = full_run("alpha-fix", "alpha fix with a gate", GOOD_VERDICT, "parked")
        question = "Proceed with the alpha-fix scope as selected?"
        entries.append(
            {"event": "GATE", "mirror": adapter.mirror_park(local_record(repo, run_id), question, repo=repo)}
        )
        result = adapter.drive_event(node, {"type": "GATE_APPROVE", "note": "approved by operator"})
        entries.append({"event": "GATE_APPROVE", "result": result})
        runner.transition(repo, FIXTURE, run_id, "verifying")
        runner.transition(repo, FIXTURE, run_id, "done", verdict=GOOD_VERDICT)
        entries.append(
            {
                "event": "LAND (verdict)",
                "mirror": adapter.mirror_transition(
                    "verifying", "done", verdict=GOOD_VERDICT, record=local_record(repo, run_id), repo=repo
                ),
            }
        )
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "landed", "proof parked: landed after approval")
        log["nodes"]["parked-approved"] = {"node": node, "run_id": run_id, "drive": entries}

        # left gated (parked, unresolved)
        run_id, node, entries = full_run("beta-build", "beta build awaiting a gate", BUILD_VERDICT, "gated")
        entries.append(
            {
                "event": "GATE",
                "mirror": adapter.mirror_park(
                    local_record(repo, run_id), "Which build scope should ship first?", repo=repo
                ),
            }
        )
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "gated", "proof gated: left gated")
        log["nodes"]["left-gated"] = {"node": node, "run_id": run_id, "drive": entries}

        # left held (blocked, not resumed)
        run_id, node, entries = full_run("alpha-fix", "alpha fix awaiting a fix", GOOD_VERDICT, "held")
        runner.transition(repo, FIXTURE, run_id, "blocked", note="proof hold: dependency still unavailable")
        entries.append(
            {
                "event": "BLOCK",
                "mirror": adapter.mirror_transition(
                    "running",
                    "blocked",
                    record=local_record(repo, run_id),
                    repo=repo,
                    note="proof hold: dependency still unavailable",
                ),
            }
        )
        state = adapter.node_state(node)
        entries.append({"final": state})
        check(state.get("state") == "held", "proof held: left held")
        log["nodes"]["left-held"] = {"node": node, "run_id": run_id, "drive": entries}

        log["board"] = adapter.board(graph)
        check(len(log["board"]) == 2, "proof: board shows exactly the gated + held nodes")
    return log


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    runid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    conf = conf_scenario(f"w3-core-conf-{runid}")
    proof = proof_scenario(f"w3-core-proof-{runid}")
    conf["failures"] = list(FAILURES)
    proof["failures"] = list(FAILURES)
    Path(argv[1]).write_text(json.dumps(conf, indent=1), encoding="utf-8")
    Path(argv[2]).write_text(json.dumps(proof, indent=1), encoding="utf-8")
    print(json.dumps({"graph_conf": conf["graph"], "graph_proof": proof["graph"], "failures": FAILURES}, indent=1))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
