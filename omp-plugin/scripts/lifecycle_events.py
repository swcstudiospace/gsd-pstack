#!/usr/bin/env python3
"""Bus-native lifecycle events for Core runs (Core 40 F31).

Every run transition driven through this module appends one
provenance-bearing event to the lifecycle bus: an append-only JSONL
log at <repo>/.gsd/_lifecycle/events.jsonl, inside the Core-owned
state tree (the path is validated through runner.assert_state_path,
so the bus can never land outside .gsd/). Checkpoint events
(run.checkpoint, the F4 seam) ride the same bus.

Event envelope (one JSON object per line, every key always present)::

    {"schema_version": 1, "seq": int >= 1,
     "event_id": "<run_id>:<seq>",
     "type": "lifecycle.transition" | "run.checkpoint",
     "run_id": str, "tool": str,
     "from": str | null, "to": str | null, "step": str | null,
     "at": "YYYY-MM-DDTHH:MM:SSZ", "actor": str,
     "table": {"version": str, "digest": str} | null,
     "note": str, "prev_digest": str, "digest": str}

Provenance is a hash chain: an event's digest is the sha256 of the
canonical JSON of the event without the digest field, and prev_digest
names the previous event's digest (the first event chains to
"GENESIS"). Any edit, deletion or reordering of history breaks the
chain, and verify_chain() recomputes it end to end. Transition events
also carry the lifecycle table pin (lifecycle_fsm, F22): the version
and digest of the transition table that authorised the move, and the
same pin is written into the run record's transition note by the
runner itself.

drive_transition() is the F31 driver: it performs the transition
through runner.transition (the runner stays the only writer of run
records) and appends the event only after the runner has persisted
the move, so the bus never claims a transition the record does not
show.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 verification failure / gate refusal, 2 usage error.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import lifecycle_fsm  # noqa: E402
import runner  # noqa: E402

SCHEMA_VERSION = 1
GENESIS = "GENESIS"
EVENT_TYPES = ("lifecycle.transition", "run.checkpoint")


def bus_path(repo: Path) -> Path:
    """The bus log path for ``repo``, gated to the Core state tree."""
    return runner.assert_state_path(repo, Path(".gsd") / "_lifecycle" / "events.jsonl")


def _canonical(event: dict) -> str:
    return json.dumps(event, sort_keys=True, separators=(",", ":"))


def _digest(event: dict) -> str:
    payload = {k: v for k, v in event.items() if k != "digest"}
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def read_events(repo: Path) -> tuple[list[dict], list[str]]:
    """All bus events in order, plus a list of read problems."""
    path = bus_path(repo)
    events: list[dict] = []
    problems: list[str] = []
    if not path.is_file():
        return events, problems
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except ValueError as exc:
            problems.append(f"line {lineno}: not valid JSON ({exc})")
    return events, problems


def append_event(repo: Path, fields: dict) -> dict:
    """Append one event under an exclusive flock; returns the event."""
    path = bus_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        existing = [
            json.loads(line)
            for line in handle.read().splitlines()
            if line.strip()
        ]
        seq = len(existing) + 1
        prev_digest = existing[-1]["digest"] if existing else GENESIS
        event = {
            "schema_version": SCHEMA_VERSION,
            "seq": seq,
            "event_id": f"{fields['run_id']}:{seq}",
            "type": fields["type"],
            "run_id": fields["run_id"],
            "tool": fields["tool"],
            "from": fields.get("from"),
            "to": fields.get("to"),
            "step": fields.get("step"),
            "at": runner._now(),
            "actor": fields.get("actor", "core-lifecycle"),
            "table": fields.get("table"),
            "note": fields.get("note", ""),
            "prev_digest": prev_digest,
        }
        event["digest"] = _digest(event)
        handle.seek(0, 2)
        handle.write(_canonical(event) + "\n")
        handle.flush()
        return event


def drive_transition(
    repo: Path,
    registry: dict,
    run_id: str,
    to: str,
    verdict: dict | None = None,
    note: str = "",
    actor: str = "core-lifecycle",
) -> tuple[int, dict, dict]:
    """Transition a run through the runner and emit its bus event.

    Returns (runner exit code, runner output, the appended event).
    The table pin rides in the record's transition note (written by
    the runner) and in the event itself.
    """
    record, _ = runner.find_run(repo, run_id)
    frm = record["status"]
    code, out = runner.transition(
        repo, registry, run_id, to, verdict=verdict, note=lifecycle_fsm.pin_note(note)
    )
    table = {"version": lifecycle_fsm.TABLE_VERSION, "digest": lifecycle_fsm.table_digest()}
    event = append_event(
        repo,
        {
            "type": "lifecycle.transition",
            "run_id": run_id,
            "tool": record["tool"],
            "from": frm,
            "to": to,
            "actor": actor,
            "table": table,
            "note": note,
        },
    )
    return code, out, event


def record_checkpoint(
    repo: Path, run_id: str, step: str, note: str = "", actor: str = "core-lifecycle"
) -> dict:
    """Append a run.checkpoint event (the F4 checkpoint seam)."""
    record, _ = runner.find_run(repo, run_id)
    return append_event(
        repo,
        {
            "type": "run.checkpoint",
            "run_id": run_id,
            "tool": record["tool"],
            "step": step,
            "actor": actor,
            "note": note,
        },
    )


def events_for(repo: Path, run_id: str) -> list[dict]:
    """All bus events for one run, in bus order."""
    events, _ = read_events(repo)
    return [event for event in events if event.get("run_id") == run_id]


def verify_chain(repo: Path) -> dict:
    """Recompute the whole hash chain; report the first break."""
    events, problems = read_events(repo)
    prev = GENESIS
    for position, event in enumerate(events, 1):
        if event.get("seq") != position:
            problems.append(f"event {position}: seq is {event.get('seq')!r}")
        if event.get("prev_digest") != prev:
            problems.append(f"event {position}: prev_digest does not chain")
        if event.get("digest") != _digest(event):
            problems.append(f"event {position}: digest does not recompute")
        prev = event.get("digest", prev)
    return {"ok": not problems, "events": len(events), "problems": problems}


def exercise(repo: Path, registry: dict) -> dict:
    """Drive one fixture run end to end, capturing its events."""
    code, out = runner.dispatch(repo, registry, prompt="alpha fix event exercise")
    run_id = out["work_order"]["run_id"]
    drive_transition(repo, registry, run_id, "running", note="work started")
    record_checkpoint(repo, run_id, "gather", note="fixture checkpoint")
    drive_transition(repo, registry, run_id, "verifying", note="work complete")
    drive_transition(
        repo, registry, run_id, "done",
        verdict=lifecycle_fsm.FIXTURE_VERDICT, note="verdict accepted",
    )
    captured = events_for(repo, run_id)
    chain = verify_chain(repo)
    record, _ = runner.find_run(repo, run_id)
    return {
        "run_id": run_id,
        "final_status": record["status"],
        "record_transitions": record["transitions"],
        "events": captured,
        "chain": chain,
        "ok": chain["ok"] and record["status"] == "done" and len(captured) == 4,
    }


def _self_test() -> int:
    failures: list[str] = []

    def expect(condition: bool, label: str) -> None:
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    registry = runner._fixture_registry()
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
        playbooks.mkdir(parents=True)
        (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
        result = exercise(repo, registry)
        expect(result["ok"], "exercise: run done, 4 events, chain ok")
        events = result["events"]
        transitions = [e for e in events if e["type"] == "lifecycle.transition"]
        expect(
            [(e["from"], e["to"]) for e in transitions]
            == [("selected", "running"), ("running", "verifying"), ("verifying", "done")],
            "transition events carry the driven from/to path",
        )
        expect(
            all(e["table"] and e["table"]["version"] == lifecycle_fsm.TABLE_VERSION for e in transitions),
            "transition events carry the table pin",
        )
        record, _ = runner.find_run(repo, result["run_id"])
        expect(
            all("lifecycle-table" in t["note"] for t in record["transitions"][1:]),
            "record transition notes carry the table pin",
        )
        # Tamper evidence: rewrite the bus with one note edited.
        path = bus_path(repo)
        lines = path.read_text(encoding="utf-8").splitlines()
        tampered = json.loads(lines[0])
        tampered["note"] = "edited after the fact"
        lines[0] = json.dumps(tampered)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        expect(not verify_chain(repo)["ok"], "tampered bus fails chain verification")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("exercise", help="drive a fixture run on a scratch repo, print its events")
    p_show = sub.add_parser("show", help="print bus events (optionally for one run)")
    p_show.add_argument("--run", default=None)
    sub.add_parser("verify", help="verify the bus hash chain")
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if args.command == "exercise":
        registry = runner._fixture_registry()
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            playbooks = repo / "plugins/pstack/skills/poteto-mode/playbooks"
            playbooks.mkdir(parents=True)
            (playbooks / "fix.md").write_text("# fix\n", encoding="utf-8")
            result = exercise(repo, registry)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "show":
        events, problems = read_events(args.repo)
        if args.run:
            events = [e for e in events if e.get("run_id") == args.run]
        print(json.dumps({"events": events, "problems": problems}, indent=2))
        return 0 if not problems else 1
    if args.command == "verify":
        chain = verify_chain(args.repo)
        print(json.dumps(chain, indent=2))
        return 0 if chain["ok"] else 1
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
