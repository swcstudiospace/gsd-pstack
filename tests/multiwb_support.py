"""Fixture builders for the multi-workbook fan-out tests (phase 44).

Loads the REAL runner/fanout_dispatch by file path and builds a temp repo
whose fixture tools declare K steps-playbook legs each, every leg carrying a
unique marker line so tests can prove a brief holds ONLY its own workbook.
"""

import importlib.util
import shlex
import sys
from collections.abc import Container, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "omp-plugin" / "scripts" / "fanout_dispatch.py"
PLAYBOOK_DIR = "plugins/pstack/skills/poteto-mode/playbooks/"


def load_fanout(name: str = "fanout_dispatch_multiwb") -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def marker(tool: str, i: int) -> str:
    return f"MARKER {tool} {i}"


def fixture_tool(name: str, playbooks: list[str]) -> dict[str, Any]:
    """Tool dict shaped like fanout_dispatch._fixture_registry's."""
    return {
        "name": name, "kind": "task", "suite_entry": None,
        "workflow": f"{name} workflow", "subagent": "single worker",
        "skills": [], "cues": [[rf"\b{name.replace('-', ' ')}\b", 5, "capability"]],
        "verification": {"playbooks": list(playbooks), "artefacts": [],
                         "done_check": f"{name} done", "ww_task": None},
        "termination": f"{name} terminates", "failure": f"{name} parks",
        "coverage": "covered",
        "entry_point": {"type": "contract",
                        "ref": "omp-plugin/docs/command-suite.md"},
        "state_dir": f".gsd/{name}",
    }


def make_repo(root: str | Path, spec: Mapping[str, int]) -> tuple[Path, dict[str, Any]]:
    """spec = {tool_name: K}; returns (repo, registry) with K ordered legs per tool."""
    repo = Path(root)
    tools = []
    for tool, k in spec.items():
        paths = []
        for i in range(1, k + 1):
            rel = f"{PLAYBOOK_DIR}{tool}-{i}.md"
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"### {tool}-{i}\n\n{marker(tool, i)}\n1. step.\n",
                            encoding="utf-8")
            paths.append(rel)
        tools.append(fixture_tool(tool, paths))
    return repo, {"registry_version": 1, "tools": tools}


def verdict_for(tool: Mapping[str, Any]) -> dict[str, Any]:
    """A shape-valid pass verdict: leg = the tool's first declared leg."""
    return {"leg": tool["verification"]["playbooks"][0], "result": "pass",
            "checks": [{"name": "verify",
                        "evidence": {"command": "exit 0", "exit_code": 0}}]}


def results_for(fanout_id: str, units: Sequence[Mapping[str, Any]],
                registry: Mapping[str, Any]) -> dict[str, Any]:
    by_name = {t["name"]: t for t in registry["tools"]}
    return {"fanout_id": fanout_id, "results": [
        {"id": u["id"], "verdict": verdict_for(by_name[u["tool"]])}
        for u in units]}


def predicates(log: Path, tag: str, k: int, failing: Container[int] = ()) -> list[str]:
    """K shell predicates; each appends `<tag>.<i>` to `log`, then exits 1 for i in failing."""
    return [f"echo {tag}.{i} >> {shlex.quote(str(log))}; "
            f"exit {1 if i in failing else 0}" for i in range(1, k + 1)]
