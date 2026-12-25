#!/usr/bin/env python3
"""Run reaper for orphaned Core runs (Core 40 F5).

A run is an ORPHAN when its record sits in a non-terminal state and
neither a transition nor a lifecycle-bus event (a run.checkpoint is a
heartbeat) is newer than the reap TTL: the driver that owned it is
gone, but the record still holds the tool's active claim, so that
tool can never dispatch again. The reaper collects
exactly those runs, and only those, through runner.transition to
failed with the reap reason in the transition note -- the runner
stays the only writer of run records, and its terminal path releases
the tool's claim.

Never touched:

* live runs -- non-terminal, with a transition or checkpoint inside the TTL;
* terminal runs -- already closed, nothing to collect;
* unrecognised files -- anything in the runs store that does not
  parse as a runner run record with a known status. The reaper
  reports them and leaves every byte alone: an unknown shape is a
  human's business, not the reaper's.

Age is measured from the newer of the record's last transition stamp
and the run's last bus event; the clock is injectable for
drills, and classification is re-checked immediately before each
collection, so a run that moves between scan and reap is skipped,
never raced.

Standard library only, like the rest of the Core tooling. Exit codes:
0 ok, 1 failure, 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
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
import tool_registry  # noqa: E402

DEFAULT_TTL_SECONDS = 3600


def _parse_stamp(value: Any) -> float | None:
    """Parse the runner's ISO-Z transition stamp to epoch seconds."""
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return parsed.timestamp()


def _heartbeats(repo: Path) -> dict[str, float]:
    """The newest bus stamp per run: a checkpoint shows life between transitions."""
    newest: dict[str, float] = {}
    events, _ = lifecycle_events.read_events(repo)
    for event in events:
        run_id, stamp = event.get("run_id"), _parse_stamp(event.get("at"))
        if isinstance(run_id, str) and stamp is not None:
            newest[run_id] = max(stamp, newest.get(run_id, stamp))
    return newest


def _classify_file(path: Path, now: float, ttl: float, heartbeats: dict[str, float]) -> dict[str, Any]:
    """Classify one store file: orphan / live / terminal / unrecognised."""
    entry: dict[str, Any] = {"path": str(path)}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {**entry, "class": "unrecognised", "reason": f"unreadable or not JSON ({exc})"}
    if (
        not isinstance(record, dict)
        or not isinstance(record.get("run_id"), str)
        or not isinstance(record.get("tool"), str)
        or record.get("status") not in runner.TRANSITIONS
        or not isinstance(record.get("transitions"), list)
        or not all(isinstance(t, dict) for t in record.get("transitions") or [])
    ):
        return {**entry, "class": "unrecognised", "reason": "not a runner run record shape"}
    entry.update({"run_id": record["run_id"], "tool": record["tool"], "status": record["status"]})
    if record["status"] in runner.TERMINAL:
        return {**entry, "class": "terminal"}
    last = record["transitions"][-1] if record["transitions"] else None
    stamp = _parse_stamp(last.get("at")) if last else None
    if stamp is None:
        return {**entry, "class": "unrecognised", "reason": "no parseable transition timestamp"}
    age = now - max(stamp, heartbeats.get(record["run_id"], stamp))
    entry["age_seconds"] = round(age, 3)
    entry["class"] = "orphan" if age > ttl else "live"
    return entry


def scan(repo: Path, ttl: float = DEFAULT_TTL_SECONDS, now: float | None = None) -> list[dict[str, Any]]:
    """Classify every file in the repo's runs store."""
    moment = time.time() if now is None else now
    base = runner.assert_state_path(repo, Path(".gsd"))
    if not base.is_dir():
        return []
    heartbeats = _heartbeats(repo)
    return [
        _classify_file(path, moment, ttl, heartbeats)
        for path in sorted(base.glob("*/runs/*.json"))
    ]


def reap(
    repo: Path,
    registry: dict[str, Any],
    ttl: float = DEFAULT_TTL_SECONDS,
    now: float | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Collect the orphans; return the reaper report."""
    moment = time.time() if now is None else now
    report: dict[str, Any] = {
        "ttl_seconds": ttl,
        "dry_run": dry_run,
        "reaped": [],
        "live": [],
        "terminal": 0,
        "unrecognised": [],
        "skipped": [],
    }
    for entry in scan(repo, ttl=ttl, now=moment):
        cls = entry["class"]
        if cls == "terminal":
            report["terminal"] += 1
        elif cls == "live":
            report["live"].append(entry)
        elif cls == "unrecognised":
            report["unrecognised"].append(entry)
        elif cls == "orphan":
            if dry_run:
                report["reaped"].append({**entry, "dry_run": True})
                continue
            # Re-check immediately before collecting: a run that has
            # moved since the scan is skipped, never raced.
            try:
                seen = len(runner.find_run(repo, entry["run_id"])[0]["transitions"])
            except runner.RunnerError as exc:
                report["skipped"].append({**entry, "reason": str(exc)})
                continue
            fresh = _classify_file(
                Path(entry["path"]), time.time() if now is None else moment, ttl, _heartbeats(repo)
            )
            if fresh["class"] != "orphan":
                report["skipped"].append({**entry, "reason": f"reclassified as {fresh['class']} before reap"})
                continue
            try:
                runner.transition(
                    repo, registry, entry["run_id"], "failed",
                    note=(
                        f"reaped: orphaned run; no transition or checkpoint for "
                        f"{entry['age_seconds']}s (ttl {ttl}s)"
                    ),
                    expect_transitions=seen,
                )
            except (runner.GateRefused, runner.RunnerError) as exc:
                report["skipped"].append({**entry, "reason": str(exc)})
                continue
            report["reaped"].append(entry)
    return report


def exercise(repo: Path, registry: dict[str, Any]) -> dict[str, Any]:
    """The matrix drill: orphan + live + unrecognised in one store."""
    import time as _time

    # Orphan: dispatched and started, then abandoned.
    _, out = runner.dispatch(repo, registry, prompt="alpha fix orphan drill")
    orphan_id = out["work_order"]["run_id"]
    runner.transition(repo, registry, orphan_id, "running")

    # An unrecognised file in the same store: not a run record at all.
    bogus = repo / ".gsd" / "alpha-fix" / "runs" / "not-a-run.json"
    bogus.write_text('{"hello": "world"}\n', encoding="utf-8")

    _time.sleep(2.2)  # let the orphan age past the drill TTL

    # Live: dispatched and started just now, well inside the TTL.
    _, out = runner.dispatch(repo, registry, prompt="beta build live drill")
    live_id = out["work_order"]["run_id"]
    runner.transition(repo, registry, live_id, "running")

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    live_path = repo / ".gsd" / "beta-build" / "runs" / f"{live_id}.json"
    live_before = digest(live_path)
    bogus_before = digest(bogus)

    report = reap(repo, registry, ttl=2.0)

    orphan, _ = runner.find_run(repo, orphan_id)
    claim = json.loads((repo / ".gsd" / "alpha-fix" / "active.json").read_text(encoding="utf-8"))
    return {
        "report": report,
        "orphan_after": {"run_id": orphan_id, "status": orphan["status"],
                         "last_transition_note": orphan["transitions"][-1]["note"]},
        "claim_after": claim,
        "live_unchanged": digest(live_path) == live_before,
        "unrecognised_unchanged": digest(bogus) == bogus_before,
        "ok": (
            orphan["status"] == "failed"
            and claim.get("run_id") is None
            and digest(live_path) == live_before
            and digest(bogus) == bogus_before
            and len(report["reaped"]) == 1
            and len(report["live"]) == 1
            and len(report["unrecognised"]) == 1
        ),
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
        (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
        result = exercise(repo, registry)
    expect(result["orphan_after"]["status"] == "failed", "seeded orphan collected to failed")
    expect("reaped" in result["orphan_after"]["last_transition_note"], "reap reason recorded on the record")
    expect(result["claim_after"].get("run_id") is None, "orphan's tool claim released")
    expect(result["live_unchanged"], "live run untouched, byte-identical")
    expect(result["unrecognised_unchanged"], "unrecognised file untouched, byte-identical")
    expect(result["ok"], "exercise ok")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--registry", type=Path, default=None)
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_reap = sub.add_parser("reap", help="collect orphaned runs")
    p_reap.add_argument("--ttl", type=float, default=DEFAULT_TTL_SECONDS)
    p_reap.add_argument("--dry-run", action="store_true")
    p_scan = sub.add_parser("scan", help="classify the store without reaping")
    p_scan.add_argument("--ttl", type=float, default=DEFAULT_TTL_SECONDS)
    sub.add_parser("exercise", help="run the matrix drill on a scratch repo")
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
            (playbooks / "build.md").write_text("# build\n", encoding="utf-8")
            result = exercise(repo, registry)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    try:
        if args.command == "scan":
            print(json.dumps(scan(args.repo, ttl=args.ttl), indent=2))
            return 0
        if args.command == "reap":
            registry_path = args.registry or (
                Path(__file__).resolve().parents[2] / tool_registry.REGISTRY_REL
            )
            registry = tool_registry.load_registry(registry_path)
            report = reap(args.repo, registry, ttl=args.ttl, dry_run=args.dry_run)
            print(json.dumps(report, indent=2))
            return 0
    except (OSError, ValueError, runner.RunnerError, runner.GateRefused) as exc:
        print(f"ERROR: {exc}")
        return 2
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
