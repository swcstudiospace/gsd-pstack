#!/usr/bin/env python3
"""Idempotent dispatch for Core runs (Core 40 F3).

runner.dispatch mints a fresh run id for every call. Its only
protection against a repeat is the same-tool concurrency refusal --
a refusal, not a result -- and it lapses the moment the first run
terminates: dispatch the identical brief again and a second run is
minted. dispatch_once adds brief-level idempotency on top.

The dispatch key is the sha256 of the canonical {prompt, explicit
tool} pair. The first dispatch of a brief goes through
runner.dispatch unchanged and, when a run is minted, the key is
recorded against its run id in the idempotency index
(<repo>/.gsd/_dispatch/idempotency.json, inside the Core-owned state
tree, written atomically). Re-dispatching the identical brief
returns the original run -- its id, its current status and its work
order -- WITHOUT invoking the runner again: no new run record, no
new selection-log line, no second claim. A different brief is a
different key and dispatches normally, subject to the runner's own
concurrency rules.

Two honest edges:

* A parked (HITL) selection mints no run, so it is never indexed;
  re-dispatching a parked brief parks again -- the same outcome,
  reported fresh each time.
* If the indexed run's record has been removed, the entry is stale:
  dispatch proceeds fresh and the entry is replaced.

Standard library only, like the rest of the Core tooling. Exit codes
mirror the runner's (0 ok, 1 fallback selection, 3 blocked/parked).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import runner  # noqa: E402
import tool_registry  # noqa: E402

INDEX_VERSION = 1


def dispatch_key(prompt: str, explicit: str | None) -> str:
    """The idempotency key for one brief."""
    payload = json.dumps(
        {"prompt": prompt, "tool": explicit}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def index_path(repo: Path) -> Path:
    """The index path for ``repo``, gated to the Core state tree."""
    return runner.assert_state_path(repo, Path(".gsd") / "_dispatch" / "idempotency.json")


def load_index(repo: Path) -> dict:
    path = index_path(repo)
    if not path.is_file():
        return {"version": INDEX_VERSION, "entries": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {"version": INDEX_VERSION, "entries": {}}
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        return {"version": INDEX_VERSION, "entries": {}}
    data["entries"] = {
        key: entry
        for key, entry in data["entries"].items()
        if isinstance(entry, dict) and isinstance(entry.get("run_id"), str)
    }
    return data


def save_index(repo: Path, index: dict) -> None:
    path = index_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(index, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def dispatch_once(
    repo: Path, registry: dict, prompt: str = "", explicit: str | None = None
) -> tuple[int, dict]:
    """Dispatch a brief idempotently; see the module docstring."""
    key = dispatch_key(prompt, explicit)
    index = load_index(repo)
    entry = index["entries"].get(key)
    if entry:
        try:
            record, _ = runner.find_run(repo, entry["run_id"])
            tool = tool_registry.tools_by_name(registry)[record["tool"]]
        except (runner.RunnerError, KeyError, TypeError, AttributeError):
            record = None  # stale entry: fall through to a fresh dispatch
        if record is not None:
            return runner.EXIT_OK, {
                "idempotent": True,
                "deduplicated": True,
                "dispatch_key": key,
                "run_id": record["run_id"],
                "tool": record["tool"],
                "status": record["status"],
                "work_order": runner._work_order(tool, record),
            }
    code, out = runner.dispatch(repo, registry, prompt=prompt, explicit=explicit)
    if "work_order" in out:
        index["entries"][key] = {
            "run_id": out["work_order"]["run_id"],
            "tool": out["work_order"]["tool"],
            "dispatched_at": runner._now(),
        }
        save_index(repo, index)
        out = {**out, "idempotent": False, "deduplicated": False, "dispatch_key": key}
    return code, out


def exercise(repo: Path, registry: dict) -> dict:
    """The matrix live exercise: identical brief twice, then a new brief."""
    brief = "alpha fix the idempotency fixture"
    code1, out1 = dispatch_once(repo, registry, prompt=brief)
    code2, out2 = dispatch_once(repo, registry, prompt=brief)
    base = runner.assert_state_path(repo, Path(".gsd"))
    records = sorted(str(p) for p in base.glob("*/runs/*.json"))
    log_lines = (
        (base / "_dispatch" / "selections.jsonl").read_text(encoding="utf-8").splitlines()
        if (base / "_dispatch" / "selections.jsonl").is_file()
        else []
    )
    # Terminate the first run, then dispatch a DIFFERENT brief: a new
    # key must mint a new run even though the tool is free again.
    runner.transition(repo, registry, out1["work_order"]["run_id"], "failed",
                      note="exercise: terminate the first run")
    code3, out3 = dispatch_once(repo, registry, prompt="beta build the other fixture")
    # And the identical brief a third time: still the original run.
    code4, out4 = dispatch_once(repo, registry, prompt=brief)
    return {
        "brief": brief,
        "first": {"exit": code1, "run_id": out1["work_order"]["run_id"], "deduplicated": out1["deduplicated"]},
        "second": {"exit": code2, "run_id": out2["run_id"], "deduplicated": out2["deduplicated"], "status": out2["status"]},
        "run_records_after_repeat": records,
        "selection_log_lines_after_repeat": len([line for line in log_lines if line.strip()]),
        "different_brief": {"exit": code3, "run_id": out3["work_order"]["run_id"]},
        "third_identical": {"exit": code4, "run_id": out4["run_id"], "deduplicated": out4["deduplicated"]},
        "ok": (
            out1["work_order"]["run_id"] == out2["run_id"] == out4["run_id"]
            and out2["deduplicated"] and out4["deduplicated"]
            and len(records) == 1
            and out3["work_order"]["run_id"] != out1["work_order"]["run_id"]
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
    expect(result["first"]["run_id"] == result["second"]["run_id"], "identical brief returns the same run id")
    expect(result["second"]["deduplicated"], "the repeat is reported as deduplicated")
    expect(len(result["run_records_after_repeat"]) == 1, "the repeat mints no second run record")
    expect(result["selection_log_lines_after_repeat"] == 1, "the repeat writes no second selection log line")
    expect(result["different_brief"]["run_id"] != result["first"]["run_id"], "a different brief mints a new run")
    expect(result["ok"], "exercise ok")
    print("SELF-TEST " + ("FAIL" if failures else "OK"))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--registry", type=Path, default=None)
    parser.add_argument("--self-test", action="store_true")
    sub = parser.add_subparsers(dest="command")
    p_dispatch = sub.add_parser("dispatch", help="dispatch a brief idempotently")
    p_dispatch.add_argument("--tool", default=None)
    p_dispatch.add_argument("--prompt", default="")
    p_dispatch.add_argument("--json", action="store_true")
    sub.add_parser("exercise", help="run the matrix live exercise on a scratch repo")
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
    if args.command == "dispatch":
        registry_path = args.registry or (
            Path(__file__).resolve().parents[2] / tool_registry.REGISTRY_REL
        )
        registry = tool_registry.load_registry(registry_path)
        try:
            code, out = dispatch_once(args.repo, registry, prompt=args.prompt, explicit=args.tool)
        except (runner.RunnerError, runner.GateRefused) as exc:
            print(f"dispatch refused: {exc}")
            return runner.EXIT_BLOCKED
        print(json.dumps(out, indent=2, default=str))
        return code
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
