#!/usr/bin/env python3
"""Workflow stacks for /gsd-poteto: cross GSD-Core/Cursor composition.

A workflow stack composes existing registered suite entries into one ordered
pipeline, names the upstream GSD-Core workflows and Cursor plugin skills it
chains, and carries circuit-breaker settings (the breaker is driven by
``check`` / ``record`` / ``state`` in phase 48). Stacks are data resources:

    omp-plugin/stacks/<id>.json        one stack per file

Nothing here copies upstream content: resource entries are repo-relative
references validated to resolve on disk. ``validate``, ``list`` and ``plan``
read only; they write nothing.

Data shape
----------
stack resource::

    {"schema_version": 1,
     "id": "<kebab-case, matches the file name>",
     "title": str, "goal": str, "when": str,
     "steps": [{"tool": "<registered tool name>", "role": str}, ...],
     "breaker": {"failure_threshold": int, "cooldown_seconds": int},
     "resources": [{"kind": "gsd-workflow" | "pstack-playbook"
                            | "cursor-skill",
                    "path": "<repo-relative path>"}, ...]}

Rules (never guesses; every violation is a named error):

* ``id`` matches ^[a-z0-9]+(-[a-z0-9]+)*$, is at most 64 chars, equals the
  file stem and is unique across the stacks directory.
* ``schema_version`` is 1. ``title`` (<= 200), ``goal`` (<= 500) and ``when``
  (<= 300) are non-empty strings.
* ``steps`` has 1..12 entries; each names a tool present in the registry, no
  tool appears twice in one stack, the tool declares a verification leg
  (playbook, artefact or WW task) and each declared playbook resolves under
  the repo. Steps run in listed order.
* ``breaker.failure_threshold`` is an integer 1..20; ``breaker.cooldown_seconds``
  is an integer 0..604800 (seconds). Booleans are not integers here.
* ``resources`` has 0..20 entries; a path is repo-relative with no ``.`` or
  ``..`` segment, resolves to a file under the repo root (symlinks must stay
  inside), is not a duplicate, and its kind matches the path:
  ``gsd-core/**.md`` is a ``gsd-workflow``, ``plugins/pstack/**/playbooks/*.md``
  a ``pstack-playbook`` and ``plugins/**/SKILL.md`` a ``cursor-skill``.

plan output::

    {"stack": {"id", "title", "goal", "when"},
     "steps": [{"index", "tool", "role", "workflow", "state_dir",
                "workbooks", "artefacts", "ww_task"}],
     "breaker": {"failure_threshold", "cooldown_seconds"},
     "resources": [{"kind", "path"}]}

Usage
-----
    workflow_stack.py [--repo ROOT] validate [--stacks DIR] [--registry PATH]
    workflow_stack.py [--repo ROOT] list     [--stacks DIR] [--registry PATH]
    workflow_stack.py [--repo ROOT] plan     --stack ID [--stacks DIR] [--registry PATH]
    workflow_stack.py --self-test

Exit codes: validate 0 valid / 1 invalid / 2 usage; list and plan 0 ok /
1 invalid or unknown / 2 usage. Result JSON goes to stdout, error JSON to
stderr, never a traceback. --self-test 0 pass / 1 fail.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

__all__ = [
    "StackError",
    "STACKS_REL",
    "REGISTRY_REL",
    "validate_stack",
    "load_stacks",
    "build_plan",
    "plan_stack",
    "self_test",
    "main",
]

SCRIPT_DIR = Path(__file__).resolve().parent
STACKS_REL = Path("omp-plugin/stacks")
REGISTRY_REL = Path("omp-plugin/registry/tools.json")

STACK_SCHEMA_VERSION = 1
STACK_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_ID_LEN = 64
MAX_STEPS = 12
MAX_RESOURCES = 20
MAX_TITLE_LEN = 200
MAX_GOAL_LEN = 500
MAX_WHEN_LEN = 300
MAX_ROLE_LEN = 40
MAX_THRESHOLD = 20
MAX_COOLDOWN_S = 604800

KINDS = ("gsd-workflow", "pstack-playbook", "cursor-skill")
_TOP_KEYS = ("schema_version", "id", "title", "goal", "when", "steps",
             "breaker", "resources")
_STEP_KEYS = ("tool", "role")
_BREAKER_KEYS = ("failure_threshold", "cooldown_seconds")
_RESOURCE_KEYS = ("kind", "path")

_TR: Any = None


class StackError(Exception):
    """A stack request violates the contract or the stack set is unusable."""


# ---------------------------------------------------------------------------
# Registry loading (sibling module, stdlib only)
# ---------------------------------------------------------------------------

def _tool_registry():
    global _TR
    if _TR is None:
        path = SCRIPT_DIR / "tool_registry.py"
        spec = importlib.util.spec_from_file_location(
            "workflow_stack_tool_registry", path)
        if spec is None or spec.loader is None:
            raise StackError(f"tool_registry.py not loadable from {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _TR = module
    return _TR


def _tools(repo: Path, registry_path: Path | None) -> dict[str, dict]:
    registry = (Path(registry_path) if registry_path is not None
                else repo / REGISTRY_REL)
    module = _tool_registry()
    try:
        loaded = module.load_registry(registry)
    except ValueError as exc:
        raise StackError(str(exc)) from None
    return module.tools_by_name(loaded)


# ---------------------------------------------------------------------------
# Validation (pure)
# ---------------------------------------------------------------------------

def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _text(value: Any, max_len: int) -> bool:
    return (isinstance(value, str) and bool(value.strip())
            and value == value.strip() and len(value) <= max_len)


def _is_safe_rel(path_text: str) -> bool:
    if not path_text or path_text != path_text.strip():
        return False
    if path_text.startswith("/") or "\\" in path_text:
        return False
    return not any(part in ("", ".", "..") for part in path_text.split("/"))


def _resolves(repo: Path, rel: str) -> bool:
    if not _is_safe_rel(rel):
        return False
    root = repo.resolve()
    try:
        target = (root / rel).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return False
    return target.is_file()


def _kind_matches(kind: str, path: str) -> bool:
    if not _is_safe_rel(path):
        return False
    if kind == "gsd-workflow":
        return path.startswith("gsd-core/") and path.endswith(".md")
    if kind == "pstack-playbook":
        return (path.startswith("plugins/pstack/") and "/playbooks/" in path
                and path.endswith(".md"))
    if kind == "cursor-skill":
        return path.startswith("plugins/") and path.endswith("/SKILL.md")
    return False


def _declares_leg(tool: dict) -> bool:
    verification = tool.get("verification")
    if not isinstance(verification, dict):
        return False
    if verification.get("playbooks") or verification.get("artefacts"):
        return True
    ww_task = verification.get("ww_task")
    return isinstance(ww_task, str) and bool(ww_task.strip())


def validate_stack(stack: Any, *, stem: str, repo: Path,
                   tools: dict[str, dict]) -> list[str]:
    """Return every validation error for one stack resource ([] = valid)."""
    if not isinstance(stack, dict):
        return ["stack: must be a JSON object"]
    errors: list[str] = []
    extra = sorted(set(stack) - set(_TOP_KEYS))
    if extra:
        errors.append(f"stack: unknown key(s): {', '.join(extra)}")
    for key in _TOP_KEYS:
        if key not in stack:
            errors.append(f"{key}: required field is missing")

    if "schema_version" in stack:
        if not _is_int(stack["schema_version"]) \
                or stack["schema_version"] != STACK_SCHEMA_VERSION:
            errors.append(f"schema_version: must be {STACK_SCHEMA_VERSION}")
    if "id" in stack:
        sid = stack["id"]
        if (not isinstance(sid, str) or not STACK_ID_RE.match(sid)
                or len(sid) > MAX_ID_LEN):
            errors.append(
                f"id: must be a kebab-case identifier of at most {MAX_ID_LEN} characters")
        elif sid != stem:
            errors.append(f"id: must match the file name '{stem}'")
    for key, limit in (("title", MAX_TITLE_LEN), ("goal", MAX_GOAL_LEN),
                       ("when", MAX_WHEN_LEN)):
        if key in stack and not _text(stack[key], limit):
            errors.append(
                f"{key}: must be a non-empty string of at most {limit} characters")

    if "steps" in stack:
        steps = stack["steps"]
        if (not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS):
            errors.append(
                f"steps: must be a non-empty list of at most {MAX_STEPS} steps")
        else:
            seen: dict[str, int] = {}
            for index, step in enumerate(steps):
                where = f"steps[{index}]"
                if not isinstance(step, dict):
                    errors.append(f"{where}: must be an object with 'tool' and 'role'")
                    continue
                extra_keys = sorted(set(step) - set(_STEP_KEYS))
                if extra_keys:
                    errors.append(f"{where}: unknown key(s): {', '.join(extra_keys)}")
                for key in _STEP_KEYS:
                    if key not in step:
                        errors.append(f"{where}: missing '{key}'")
                if "tool" in step:
                    tool_name = step["tool"]
                    if not isinstance(tool_name, str) or not tool_name:
                        errors.append(f"{where}.tool: must be a non-empty tool name")
                    elif tool_name not in tools:
                        errors.append(f"{where}.tool: unknown tool '{tool_name}'")
                    elif tool_name in seen:
                        errors.append(
                            f"{where}.tool: duplicate tool '{tool_name}' "
                            f"(also steps[{seen[tool_name]}])")
                    else:
                        seen[tool_name] = index
                        tool = tools[tool_name]
                        if not _declares_leg(tool):
                            errors.append(
                                f"{where}.tool: tool '{tool_name}' declares no verification leg")
                        verification = tool.get("verification") or {}
                        for playbook in verification.get("playbooks") or []:
                            if not _resolves(repo, playbook):
                                errors.append(
                                    f"{where}.tool: playbook '{playbook}' does not resolve")
                if "role" in step and not _text(step["role"], MAX_ROLE_LEN):
                    errors.append(
                        f"{where}.role: must be a non-empty string of at most "
                        f"{MAX_ROLE_LEN} characters")

    if "breaker" in stack:
        breaker = stack["breaker"]
        if not isinstance(breaker, dict):
            errors.append("breaker: must be an object")
        else:
            extra_keys = sorted(set(breaker) - set(_BREAKER_KEYS))
            if extra_keys:
                errors.append(f"breaker: unknown key(s): {', '.join(extra_keys)}")
            threshold = breaker.get("failure_threshold")
            if not _is_int(threshold) or not 1 <= threshold <= MAX_THRESHOLD:
                errors.append(
                    f"breaker.failure_threshold: must be an integer 1..{MAX_THRESHOLD}")
            cooldown = breaker.get("cooldown_seconds")
            if not _is_int(cooldown) or not 0 <= cooldown <= MAX_COOLDOWN_S:
                errors.append(
                    f"breaker.cooldown_seconds: must be an integer 0..{MAX_COOLDOWN_S}")

    if "resources" in stack:
        resources = stack["resources"]
        if (not isinstance(resources, list)
                or len(resources) > MAX_RESOURCES):
            errors.append(
                f"resources: must be a list of at most {MAX_RESOURCES} resources")
        else:
            seen_paths: dict[str, int] = {}
            for index, resource in enumerate(resources):
                where = f"resources[{index}]"
                if not isinstance(resource, dict):
                    errors.append(f"{where}: must be an object with 'kind' and 'path'")
                    continue
                extra_keys = sorted(set(resource) - set(_RESOURCE_KEYS))
                if extra_keys:
                    errors.append(f"{where}: unknown key(s): {', '.join(extra_keys)}")
                for key in _RESOURCE_KEYS:
                    if key not in resource:
                        errors.append(f"{where}: missing '{key}'")
                kind = resource.get("kind")
                if "kind" in resource and (
                        not isinstance(kind, str) or kind not in KINDS):
                    errors.append(
                        f"{where}.kind: must be one of {', '.join(KINDS)}")
                    kind = None
                if "path" in resource:
                    path = resource["path"]
                    if not isinstance(path, str) or not _is_safe_rel(path):
                        errors.append(
                            f"{where}.path: must be a repo-relative path without '.' or '..'")
                    elif kind is not None and not _kind_matches(kind, path):
                        errors.append(f"{where}.path: does not match kind '{kind}'")
                    elif path in seen_paths:
                        errors.append(
                            f"{where}.path: duplicate resource '{path}' "
                            f"(also resources[{seen_paths[path]}])")
                    elif not _resolves(repo, path):
                        errors.append(
                            f"{where}.path: does not resolve to a file under the repo: '{path}'")
                    else:
                        seen_paths[path] = index
    return errors


# ---------------------------------------------------------------------------
# Loading and planning
# ---------------------------------------------------------------------------

def load_stacks(repo: Path, stacks_dir: Path | None = None,
                registry_path: Path | None = None) -> tuple[list[dict], list[dict]]:
    """Return (valid stacks sorted by id, errors). Never raises on bad data."""
    directory = (Path(stacks_dir) if stacks_dir is not None
                 else repo / STACKS_REL)
    try:
        tools = _tools(repo, registry_path)
    except StackError as exc:
        return [], [{"stack": "<registry>", "error": str(exc)}]
    if not directory.is_dir():
        return [], [{"stack": "<stacks>",
                     "error": f"stacks directory not found: {directory}"}]
    stacks: list[dict] = []
    errors: list[dict] = []
    seen: dict[str, str] = {}
    for path in sorted(directory.glob("*.json"), key=lambda item: item.name):
        label = path.name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append({"stack": label,
                           "error": f"unreadable or not valid JSON: {exc}"})
            continue
        problems = validate_stack(data, stem=path.stem, repo=repo, tools=tools)
        if problems:
            errors.extend({"stack": label, "error": problem}
                          for problem in problems)
            continue
        stack_id = data["id"]
        if stack_id in seen:
            errors.append(
                {"stack": label,
                 "error": f"id: duplicate stack id '{stack_id}' (also {seen[stack_id]})"})
            continue
        seen[stack_id] = label
        stacks.append(data)
    stacks.sort(key=lambda stack: stack["id"])
    return stacks, errors


def build_plan(stack: dict, tools: dict[str, dict]) -> dict:
    """Resolve one validated stack to its ordered plan (deterministic)."""
    steps = []
    for index, step in enumerate(stack["steps"], start=1):
        tool = tools[step["tool"]]
        verification = tool.get("verification") or {}
        steps.append({
            "index": index,
            "tool": step["tool"],
            "role": step["role"],
            "workflow": tool.get("workflow"),
            "state_dir": tool.get("state_dir"),
            "workbooks": list(verification.get("playbooks") or []),
            "artefacts": list(verification.get("artefacts") or []),
            "ww_task": verification.get("ww_task"),
        })
    return {
        "stack": {key: stack[key] for key in ("id", "title", "goal", "when")},
        "steps": steps,
        "breaker": dict(stack["breaker"]),
        "resources": [dict(resource) for resource in stack["resources"]],
    }


def plan_stack(repo: Path, stack_id: str, stacks_dir: Path | None = None,
               registry_path: Path | None = None) -> dict:
    """Resolve one stack; raise StackError when unknown or the set is invalid."""
    stacks, errors = load_stacks(repo, stacks_dir, registry_path)
    match = next((stack for stack in stacks if stack["id"] == stack_id), None)
    if match is None:
        details = "; ".join(
            f"{entry['stack']}: {entry['error']}" for entry in errors)
        suffix = f" (stack set invalid: {details})" if details else ""
        raise StackError(f"unknown stack {stack_id!r}{suffix}")
    return build_plan(match, _tools(repo, registry_path))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def _out(payload: dict) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def _stack_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--stacks", default=None,
                        help="stacks directory (default: <repo>/omp-plugin/stacks)")
    parser.add_argument("--registry", default=None,
                        help="registry path (default: <repo>/omp-plugin/registry/tools.json)")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture_tool(name: str, playbook: str) -> dict:
    return {
        "name": name,
        "kind": "task",
        "suite_entry": None,
        "workflow": f"{name} workflow",
        "subagent": "single worker",
        "skills": [],
        "cues": [],
        "verification": {
            "playbooks": [playbook],
            "artefacts": [],
            "done_check": "done when the probe passes",
            "ww_task": None,
        },
        "termination": "terminates on a pass verdict",
        "failure": "parks on a failing probe",
        "coverage": "covered",
        "entry_point": {"type": "contract",
                        "ref": "omp-plugin/docs/command-suite.md#alpha"},
        "state_dir": f".gsd/{name}",
    }


def self_test() -> int:
    checks = 0
    failures: list[str] = []

    def check(condition: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            failures.append(label)

    playbook = "plugins/pstack/skills/poteto-mode/playbooks/feature.md"
    gsd_workflow = "gsd-core/gsd-core/workflows/plan-phase.md"
    skill = "plugins/cursor-team-kit/skills/review-and-ship/SKILL.md"

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        for rel in (playbook, gsd_workflow, skill):
            _write(repo / rel, f"# {rel}\n")
        tools = {
            "alpha-tool": _fixture_tool("alpha-tool", playbook),
            "beta-tool": _fixture_tool("beta-tool", playbook),
        }
        registry = {"registry_version": 1,
                    "tools": [tools["alpha-tool"], tools["beta-tool"]]}
        _write(repo / REGISTRY_REL, json.dumps(registry))
        stack = {
            "schema_version": 1,
            "id": "alpha-stack",
            "title": "Alpha stack",
            "goal": "exercise the stack validator",
            "when": "a fixture run",
            "steps": [
                {"tool": "alpha-tool", "role": "first"},
                {"tool": "beta-tool", "role": "second"},
            ],
            "breaker": {"failure_threshold": 2, "cooldown_seconds": 60},
            "resources": [
                {"kind": "gsd-workflow", "path": gsd_workflow},
                {"kind": "pstack-playbook", "path": playbook},
                {"kind": "cursor-skill", "path": skill},
            ],
        }
        _write(repo / STACKS_REL / "alpha-stack.json", json.dumps(stack))

        def errors_for(candidate: dict) -> list[str]:
            return validate_stack(candidate, stem="alpha-stack", repo=repo,
                                  tools=tools)

        check(errors_for(stack) == [], "fixture stack validates clean")
        stacks, errors = load_stacks(repo)
        check(errors == [] and [s["id"] for s in stacks] == ["alpha-stack"],
              "load_stacks returns the sorted valid stack")

        plan = plan_stack(repo, "alpha-stack")
        check([step["tool"] for step in plan["steps"]] == ["alpha-tool", "beta-tool"],
              "plan keeps step order")
        check(plan["steps"][0]["workbooks"] == [playbook],
              "plan resolves the step workbook")
        check(json.dumps(plan, sort_keys=True) == json.dumps(
            plan_stack(repo, "alpha-stack"), sort_keys=True),
              "plan is deterministic on re-run")

        bad = json.loads(json.dumps(stack))
        bad["steps"][0]["tool"] = "nope"
        check(any("unknown tool 'nope'" in error for error in errors_for(bad)),
              "unknown tool caught")

        bad = json.loads(json.dumps(stack))
        bad["steps"][1]["tool"] = "alpha-tool"
        check(any("duplicate tool 'alpha-tool'" in error for error in errors_for(bad)),
              "duplicate tool caught")

        bad = json.loads(json.dumps(stack))
        bad["resources"][0]["kind"] = "cursor-skill"
        check(any("does not match kind" in error for error in errors_for(bad)),
              "kind/path mismatch caught")

        bad = json.loads(json.dumps(stack))
        bad["resources"][0]["path"] = "../escape.md"
        check(any("repo-relative path" in error for error in errors_for(bad)),
              "path traversal caught")

        bad = json.loads(json.dumps(stack))
        bad["resources"][0]["path"] = "gsd-core/gsd-core/workflows/missing.md"
        check(any("does not resolve" in error for error in errors_for(bad)),
              "missing resource caught")

        bad = json.loads(json.dumps(stack))
        bad["breaker"]["failure_threshold"] = 0
        check(any("failure_threshold" in error for error in errors_for(bad)),
              "breaker threshold caught")

        bad = json.loads(json.dumps(stack))
        bad["breaker"]["cooldown_seconds"] = True
        check(any("cooldown_seconds" in error for error in errors_for(bad)),
              "boolean cooldown rejected")

        bad = json.loads(json.dumps(stack))
        bad["id"] = "other-stack"
        check(any("must match the file name" in error for error in errors_for(bad)),
              "id/file-name mismatch caught")

        try:
            plan_stack(repo, "missing-stack")
            check(False, "unknown stack raises")
        except StackError:
            check(True, "unknown stack raises")

    if failures:
        print("SELF-TEST FAIL")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Validate, list and plan /gsd-poteto workflow stack resources.",
        epilog="Exit codes: 0 ok, 1 invalid or unknown, 2 usage. --self-test 0/1.")
    parser.add_argument("--repo", default=".", help="repo root (default: cwd)")
    parser.add_argument("--self-test", action="store_true",
                        help="run in-memory fixture drills")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate every stack resource")
    _stack_args(validate)
    listing = sub.add_parser("list", help="list the valid stacks as JSON")
    _stack_args(listing)
    plan = sub.add_parser("plan", help="print the resolved plan for one stack")
    plan.add_argument("--stack", required=True)
    _stack_args(plan)
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.command:
        parser.print_usage(sys.stderr)
        return 2
    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        _error(f"repo is not a directory: {args.repo}")
        return 2
    stacks_dir = Path(args.stacks) if args.stacks else None
    registry = Path(args.registry) if args.registry else None

    if args.command == "validate":
        stacks, errors = load_stacks(repo, stacks_dir, registry)
        ok = not errors
        _out({"ok": ok, "count": len(stacks),
              "stacks": [stack["id"] for stack in stacks],
              "errors": errors})
        return 0 if ok else 1

    if args.command == "list":
        stacks, errors = load_stacks(repo, stacks_dir, registry)
        if errors:
            _error("stacks invalid: " + "; ".join(
                f"{entry['stack']}: {entry['error']}" for entry in errors))
            return 1
        rows = [{
            "id": stack["id"],
            "title": stack["title"],
            "when": stack["when"],
            "steps": [step["tool"] for step in stack["steps"]],
            "breaker": dict(stack["breaker"]),
        } for stack in stacks]
        _out({"count": len(rows), "stacks": rows})
        return 0

    if args.command == "plan":
        try:
            payload = plan_stack(repo, args.stack, stacks_dir, registry)
        except StackError as exc:
            _error(str(exc))
            return 1
        _out(payload)
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
