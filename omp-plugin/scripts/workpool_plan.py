#!/usr/bin/env python3
"""Autonomous workpool planner (v15 phase 62, stdlib only).

Turns one assignment (``goal`` plus ``units``, the shape
``fanout_dispatch.py`` takes) into a deterministic pool plan for up to
``--pool-size`` concurrent subagents (default 10, max 32).  Every unit gets
its own subcommand and its own workbook(s), selected by the same registry
rules fan-out dispatch uses (``runner.select_tool`` plus the tool's
steps-playbook legs); nothing is guessed.

Data shape (named first)
------------------------
::

    {"pool_id": "pool-<12 hex>", "goal", "pool_size", "registry_tools",
     "units": [{"id", "task", "tool", "status": "bound"|"parked",
                "selection_mode", "reason", "workbooks": [...],
                "wave", "worker", "agent", "affinity", "defer_reason",
                "verify"}],
     "waves":   [{"wave", "units": [ids], "tools": [...], "workers": [...]}],
     "workers": [{"worker", "units": [ids], "workbooks": [...]}],
     "shared_workbooks": {path: [unit ids]},
     "assignments": [{"wave", "assignment": {goal, units}}],
     "bound", "parked", "would_persist": false}

Scheduling rules (deterministic, input order preserved)
-------------------------------------------------------
* A wave holds at most ``pool_size`` units and at most ONE unit per
  subcommand (the runner permits one live run per tool).  A second unit of
  an already-claimed subcommand is deferred to the next wave (not parked):
  it re-uses the same workbook, so the pool can run the same workbook twice
  while different subcommands run different workbooks side by side.
* Worker choice prefers the free worker that already handled one of the
  unit's workbooks (context affinity: a pool worker keeps its conversation),
  then the least-loaded, then the lowest index.
* Parked units (ambiguous or low-confidence selection, no steps-playbook
  leg, unresolved leg, bad ``verify`` shape) keep their reason and never
  reach an assignment: HITL decides, never a guess.
* ``agent`` is the Swarm roster hint for the tool from
  ``omp-plugin/registry/swarm-roles.json`` (``task`` when unmapped).

``plan`` mutates nothing.  ``--persist`` writes
``.gsd/_pool/<pool_id>/plan.json`` and ``wave-<n>.assignment.json``
atomically; the pool id is a hash of the plan, so re-persisting is
idempotent.  Each wave assignment pins its tools, so
``fanout_dispatch.py dispatch --assignment <wave file>`` binds exactly what
the plan decided.

Usage:
    workpool_plan.py plan --assignment FILE|- [--pool-size N] [--repo DIR]
                          [--registry PATH] [--roles PATH] [--persist]
    workpool_plan.py --self-test

Exit codes: 0 every unit bound, 1 some unit parked, 2 usage/io error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Container

if TYPE_CHECKING:
    from types import ModuleType

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

POOL_DEFAULT = 10
POOL_MAX = 32
POOL_SUBDIR = "_pool"
DEFAULT_ROLES = Path(__file__).resolve().parent.parent / "registry" / "swarm-roles.json"
ROLES_SCHEMA_VERSION = 1
GENERIC_AGENT = "task"
ROSTER = (
    "a01-orchestrator",
    "a02-requirements",
    "a03-architect",
    "a04-ux-designer",
    "a05-backend",
    "a06-frontend",
    "a07-data",
    "a08-qa",
    "a09-reviewer",
    "a10-security",
    "a11-devops",
    "a12-release",
    "a13-observability",
    "a14-maintenance",
    "a15-docs",
    "a16-cloud-architect",
    "a17-platform-engineer",
    "a18-supply-chain",
    "a19-event-driven",
    "a20-finops",
    "a21-cluster-ops",
    "a22-gitops",
    "a23-mesh-network",
    "a24-cluster-security",
    "a25-resilience",
    "a26-smart-contract",
    "a27-contract-audit",
    "a28-chain-infra",
    "a29-dapp-wallet",
    "a30-custody-compliance",
)


class PoolError(Exception):
    """A usage-class violation (exit 2)."""


def _load_sibling(name: str) -> ModuleType:
    path = Path(__file__).resolve().parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"workpool_{name}", path)
    if spec is None or spec.loader is None:
        raise PoolError(f"sibling module {name}.py not loadable from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


if TYPE_CHECKING:
    import fanout_dispatch as fanout
    import tool_registry
else:
    fanout = _load_sibling("fanout_dispatch")
    tool_registry = fanout.tool_registry


def validate_roles(roles: object, tool_names: Container[str]) -> dict[str, str]:
    """Return the tool -> agent map of a roles document, or raise PoolError."""
    if not isinstance(roles, dict):
        raise PoolError("roles: must be a JSON object")
    extra = sorted(set(roles) - {"schema_version", "default_agent", "tools"})
    if extra:
        raise PoolError(f"roles: unknown key(s): {', '.join(extra)}")
    version = roles.get("schema_version")
    if isinstance(version, bool) or version != ROLES_SCHEMA_VERSION:
        raise PoolError(f"roles.schema_version must be {ROLES_SCHEMA_VERSION}")
    if roles.get("default_agent") != GENERIC_AGENT:
        raise PoolError(f"roles.default_agent must be {GENERIC_AGENT!r}")
    mapping = roles.get("tools")
    if not isinstance(mapping, dict):
        raise PoolError("roles.tools: must be an object")
    allowed = set(ROSTER) | {GENERIC_AGENT}
    for tool in sorted(mapping):
        if tool not in tool_names:
            raise PoolError(f"roles.tools: unknown registry tool {tool!r}")
        if not isinstance(mapping[tool], str) or mapping[tool] not in allowed:
            raise PoolError(f"roles.tools.{tool}: {mapping[tool]!r} is not a Swarm roster agent or {GENERIC_AGENT!r}")
    return dict(mapping)


def load_roles(path: str | Path, tool_names: Container[str]) -> dict[str, str]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PoolError(f"roles unreadable: {exc}") from exc
    return validate_roles(document, tool_names)


def _check_pool_size(pool_size: object) -> int:
    if isinstance(pool_size, bool) or not isinstance(pool_size, int) or not 1 <= pool_size <= POOL_MAX:
        raise PoolError(f"pool_size must be an integer 1..{POOL_MAX}")
    return pool_size


def _schedule(bound: list[dict[str, Any]], pool_size: int) -> list[list[dict[str, Any]]]:
    """Waves of at most pool_size units with distinct subcommands."""
    waves: list[list[dict[str, Any]]] = []
    pending = list(bound)
    while pending:
        tools: set[str] = set()
        chosen: list[dict[str, Any]] = []
        rest: list[dict[str, Any]] = []
        for unit in pending:
            if len(chosen) < pool_size and unit["tool"] not in tools:
                chosen.append(unit)
                tools.add(unit["tool"])
            else:
                reason = "same-tool" if unit["tool"] in tools else "pool-full"
                unit["defer_reason"] = f"{reason}: deferred to wave {len(waves) + 2}"
                rest.append(unit)
        waves.append(chosen)
        pending = rest
    return waves


def _assign_workers(waves: list[list[dict[str, Any]]], pool_size: int) -> None:
    seen: dict[int, set[str]] = {w: set() for w in range(1, pool_size + 1)}
    load: dict[int, int] = dict.fromkeys(range(1, pool_size + 1), 0)
    for chosen in waves:
        free = set(range(1, pool_size + 1))
        for unit in chosen:
            wanted = set(unit["workbooks"])
            worker = max(free, key=lambda w: (len(seen[w] & wanted), -load[w], -w))
            unit["affinity"] = bool(seen[worker] & wanted)
            unit["worker"] = worker
            free.discard(worker)
            load[worker] += 1
            seen[worker] |= wanted


def plan_pool(
    repo: Path,
    registry: dict[str, Any],
    assignment: dict[str, Any],
    pool_size: int = POOL_DEFAULT,
    roles: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Pure pool plan: zero writes, deterministic."""
    _check_pool_size(pool_size)
    try:
        goal, units = fanout.validate_assignment(assignment)
        by_name = tool_registry.tools_by_name(registry)
        bindings = [fanout.resolve_binding(repo, registry, unit, by_name) for unit in units]
    except fanout.FanoutError as exc:
        raise PoolError(str(exc)) from exc
    roles = roles or {}
    out: list[dict[str, Any]] = []
    for unit, binding in zip(units, bindings):
        bound = binding["status"] == "bound"
        out.append(
            {
                "id": unit["id"],
                "task": unit["task"],
                "tool": binding["tool"],
                "status": binding["status"],
                "selection_mode": binding["selection_mode"],
                "reason": binding["reason"],
                "workbooks": fanout.unit_workbooks(binding) if bound else [],
                "wave": None,
                "worker": None,
                "affinity": False,
                "defer_reason": None,
                "agent": roles.get(binding["tool"], GENERIC_AGENT) if bound else None,
                "verify": unit["verify"],
            }
        )
    bound_units = [u for u in out if u["status"] == "bound"]
    waves = _schedule(bound_units, pool_size)
    _assign_workers(waves, pool_size)
    for number, chosen in enumerate(waves, start=1):
        for unit in chosen:
            unit["wave"] = number
    payload = _summarise(goal, pool_size, registry, out, waves)
    return (0 if len(bound_units) == len(out) else 1), payload


def _summarise(
    goal: str,
    pool_size: int,
    registry: dict[str, Any],
    out: list[dict[str, Any]],
    waves: list[list[dict[str, Any]]],
) -> dict[str, Any]:
    wave_rows = [
        {
            "wave": n,
            "units": [u["id"] for u in chosen],
            "tools": [u["tool"] for u in chosen],
            "workers": [u["worker"] for u in chosen],
        }
        for n, chosen in enumerate(waves, start=1)
    ]
    by_worker: dict[int, list[dict[str, Any]]] = {}
    for chosen in waves:
        for unit in chosen:
            by_worker.setdefault(unit["worker"], []).append(unit)
    worker_rows = [
        {
            "worker": w,
            "units": [u["id"] for u in rows],
            "workbooks": sorted({p for u in rows for p in u["workbooks"]}),
        }
        for w, rows in sorted(by_worker.items())
    ]
    users: dict[str, list[str]] = {}
    for unit in out:
        for path in unit["workbooks"]:
            users.setdefault(path, []).append(unit["id"])
    shared = {p: ids for p, ids in sorted(users.items()) if len(ids) > 1}
    assignments = [
        {
            "wave": n,
            "assignment": {
                "goal": goal,
                "units": [{"id": u["id"], "task": u["task"], "tool": u["tool"], "verify": u["verify"]} for u in chosen],
            },
        }
        for n, chosen in enumerate(waves, start=1)
    ]
    bound = sum(1 for u in out if u["status"] == "bound")
    core = {"goal": goal, "pool_size": pool_size, "units": out}
    digest = hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return {
        "pool_id": f"pool-{digest.hexdigest()[:12]}",
        "goal": goal,
        "pool_size": pool_size,
        "registry_tools": len(registry["tools"]),
        "units": out,
        "waves": wave_rows,
        "workers": worker_rows,
        "shared_workbooks": shared,
        "assignments": assignments,
        "bound": bound,
        "parked": len(out) - bound,
        "would_persist": False,
    }


def pool_dir(repo: Path, pool_id: str) -> Path:
    return repo / ".gsd" / POOL_SUBDIR / pool_id


def persist(repo: Path, payload: dict[str, Any]) -> Path:
    """Write the plan and one assignment file per wave; return the directory."""
    directory = pool_dir(repo, payload["pool_id"])
    for part in (repo / ".gsd", repo / ".gsd" / POOL_SUBDIR, directory):
        if part.is_symlink():
            raise PoolError(f"{part.name} is a symlink; refusing to persist")
    for row in payload["assignments"]:
        fsio.atomic_write_json(directory / f"wave-{row['wave']}.assignment.json", row["assignment"], mode=0o600)
    stored = dict(payload, would_persist=True)
    fsio.atomic_write_json(directory / "plan.json", stored, mode=0o600)
    return directory


def _fixture(repo: Path) -> dict[str, Any]:
    base = "plugins/pstack/skills/poteto-mode/playbooks/"

    def tool(name: str, playbooks: list[str]) -> dict[str, Any]:
        return {
            "name": name,
            "kind": "task",
            "suite_entry": None,
            "workflow": f"{name} workflow",
            "subagent": "single worker",
            "skills": [],
            "cues": [[rf"\b{name.replace('-', ' ')}\b", 5, "capability"]],
            "verification": {"playbooks": playbooks, "artefacts": [], "done_check": f"{name} done", "ww_task": None},
            "termination": f"{name} terminates",
            "failure": f"{name} parks",
            "coverage": "covered",
            "entry_point": {"type": "contract", "ref": "omp-plugin/docs/command-suite.md"},
            "state_dir": f".gsd/{name}",
        }

    for stem in ("shared", "solo"):
        path = repo / base / f"{stem}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"### {stem}\n\n1. step.\n", encoding="utf-8")
    return {
        "registry_version": 1,
        "tools": [
            tool("alpha-fix", [base + "shared.md"]),
            tool("beta-build", [base + "shared.md"]),
            tool("gamma-watch", [base + "solo.md"]),
            tool("no-leg", []),
        ],
    }


def self_test() -> int:
    failures: list[str] = []

    def expect(cond: object, label: str) -> None:
        print(f"{'PASS' if cond else 'FAIL'}: {label}")
        if not cond:
            failures.append(label)

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        registry = _fixture(repo)
        units = [
            {"id": "u1", "task": "alpha fix one", "tool": None, "verify": "exit 0"},
            {"id": "u2", "task": "alpha fix two", "tool": None, "verify": "exit 0"},
            {"id": "u3", "task": "beta build it", "tool": None, "verify": "exit 0"},
            {"id": "u4", "task": "gamma watch it", "tool": None, "verify": "exit 0"},
            {"id": "u5", "task": "no leg here", "tool": "no-leg", "verify": "exit 0"},
        ]
        code, out = plan_pool(repo, registry, {"goal": "g", "units": units}, pool_size=3)
        expect(code == 1 and out["bound"] == 4 and out["parked"] == 1, "4 bound, 1 parked, exit 1")
        wave = {u["id"]: u["wave"] for u in out["units"]}
        expect(wave["u1"] == 1 and wave["u2"] == 2, "same subcommand deferred to the next wave")
        expect(
            wave["u3"] == 1 and wave["u4"] == 1 and wave["u5"] is None,
            "distinct subcommands share wave 1; parked unit has no wave",
        )
        expect(len(out["waves"][0]["units"]) <= 3, "wave respects pool size")
        expect(
            list(out["shared_workbooks"].values()) == [["u1", "u2", "u3"]],
            "workbook shared across subcommands and waves is reported",
        )
        worker = {u["id"]: u["worker"] for u in out["units"]}
        expect(
            worker["u2"] == worker["u1"] and next(u for u in out["units"] if u["id"] == "u2")["affinity"],
            "second use of a workbook returns to its worker",
        )
        _, again = plan_pool(repo, registry, {"goal": "g", "units": units}, pool_size=3)
        expect(json.dumps(out, sort_keys=True) == json.dumps(again, sort_keys=True), "plan is byte-identical on re-run")
        expect(not (repo / ".gsd").exists(), "plan writes nothing")
        directory = persist(repo, out)
        first = (directory / "plan.json").read_bytes()
        persist(repo, out)
        expect(
            first == (directory / "plan.json").read_bytes() and (directory / "wave-2.assignment.json").is_file(),
            "persist is idempotent and writes one file per wave",
        )
        try:
            plan_pool(repo, registry, {"goal": "g", "units": units}, pool_size=0)
            expect(False, "pool_size 0 refused")
        except PoolError:
            expect(True, "pool_size 0 refused")
    if failures:
        print(f"self-test FAILED: {len(failures)} check(s)", file=sys.stderr)
        return 1
    print("self-test OK")
    return 0


def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="workpool_plan.py", description=__doc__.split("\n", 1)[0])
    parser.add_argument("--self-test", action="store_true", help="run the built-in checks and exit")
    sub = parser.add_subparsers(dest="command")
    plan = sub.add_parser("plan", help="plan a pool from an assignment")
    plan.add_argument("--assignment", required=True, help="assignment JSON file, or - for stdin")
    plan.add_argument("--pool-size", type=int, default=POOL_DEFAULT)
    plan.add_argument("--repo", default=".")
    plan.add_argument("--registry", default=str(fanout.DEFAULT_REGISTRY))
    plan.add_argument("--roles", default=str(DEFAULT_ROLES))
    plan.add_argument("--persist", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.command != "plan":
        parser.print_usage(sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if args.assignment == "-" else Path(args.assignment).read_text(encoding="utf-8")
        assignment = json.loads(text)
        registry = fanout.load_registry(args.registry)
        names = set(tool_registry.tools_by_name(registry))
        roles = load_roles(args.roles, names)
        repo = Path(args.repo).resolve()
        code, payload = plan_pool(repo, registry, assignment, args.pool_size, roles)
        if args.persist:
            persist(repo, payload)
            payload = dict(payload, would_persist=True)
    except (OSError, ValueError, PoolError, fanout.FanoutError) as exc:
        _error(str(exc))
        return 2
    print(json.dumps(payload, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
