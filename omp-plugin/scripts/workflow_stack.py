#!/usr/bin/env python3
"""Workflow stacks for /gsd-poteto: cross GSD-Core/Cursor composition.

A workflow stack composes existing registered suite entries into one ordered
pipeline, names the upstream GSD-Core workflows and Cursor plugin skills it
chains, and carries circuit-breaker settings. Stacks are data resources and
each stack has one breaker state file:

    omp-plugin/stacks/<id>.json                  one stack per file
    .gsd/workflow-stacks/<id>/breaker.json       breaker state (record)

Nothing here copies upstream content: resource entries are repo-relative
references validated to resolve on disk. ``validate``, ``list``, ``plan``,
``check`` and ``state`` read only; ``record`` writes only the breaker state
file, and only when the breaker admits the run.

Data shape
----------
stack resource::

    {"schema_version": 1,
     "id": "<kebab-case, matches the file name>",
     "title": str, "goal": str, "when": str,
     "steps": [{"tool": "<registered tool name>", "role": str,
                "lanes": ["<tool name>", ...]   # optional}, ...],
     "breaker": {"failure_threshold": int, "cooldown_seconds": int},
     "resources": [{"kind": "gsd-workflow" | "pstack-playbook"
                            | "cursor-skill" | "superpowers-skill",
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
* ``lanes`` (optional, 1..9 tool names) makes a step a parallel fan-out: the
  step's ``tool`` and every lane run CONCURRENTLY on different subagents, each
  on its own subcommand and its own steps-playbook workbook(s); the step
  passes only when every lane passes. A lane tool follows the ``steps`` tool
  rules, must own at least one ``/playbooks/`` workbook, and no tool may
  appear twice anywhere in the stack (lanes included).
* ``breaker.failure_threshold`` is an integer 1..20; ``breaker.cooldown_seconds``
  is an integer 0..604800 (seconds). Booleans are not integers here.
* ``resources`` has 0..20 entries; a path is repo-relative with no ``.`` or
  ``..`` segment, resolves to a file under the repo root (symlinks must stay
  inside), is not a duplicate, and its kind matches the path:
  ``gsd-core/**.md`` is a ``gsd-workflow``, ``plugins/pstack/**/playbooks/*.md``
  a ``pstack-playbook``, ``plugins/**/SKILL.md`` a ``cursor-skill`` and
  ``superpowers/skills/*/SKILL.md`` a ``superpowers-skill``.

plan output::

    {"stack": {"id", "title", "goal", "when"},
     "steps": [{"index", "tool", "role", "workflow", "state_dir",
                "workbooks", "artefacts", "ww_task",
                "lanes": [{"tool", "workflow", "state_dir", "workbooks"}]
                          # only on a step that declares lanes}],
     "breaker": {"failure_threshold", "cooldown_seconds"},
     "resources": [{"kind", "path"}]}

breaker state file (``record`` writes it atomically, temp + fsync +
os.replace; a symlink is refused; ``state`` / ``check`` only read; ``record``
holds a flock on the sidecar ``breaker.lock`` across load, apply and save)::

    {"schema_version": 1, "stack": "<id>",
     "state": "closed" | "open" | "half_open",
     "consecutive_failures": int, "opened_at": "TS" | null,
     "trips": int, "closes": int,
     "last_run_at": "TS" | null, "last_outcome": "pass" | "fail" | null}

Circuit breaker rules (helpers take an explicit UTC ``--now``
YYYY-MM-DDTHH:MM:SSZ and never read the wall clock; the CLI defaults
``--now`` to the current UTC time when omitted):

* ``closed`` admits a run. A passing run keeps it closed and resets
  consecutive failures; a failing run increments consecutive failures and
  opens the breaker once they reach ``failure_threshold`` (``opened_at`` =
  now, ``trips`` + 1).
* ``open`` refuses a run (exit 3) until ``opened_at + cooldown_seconds``.
  After the cooldown the next run is the probe: a pass closes the breaker
  (``closes`` + 1, failures reset) and a failure re-opens it (``opened_at``
  = now, ``trips`` + 1).
* A result file is ``{"stack"?: id, "steps": [{"index", "tool", "ok",
  "evidence"?, "run_id"?}]}``: either every step of the stack in order and
  ok, or a prefix ending in one ``ok: false`` (a stack stops at the first
  failure). Anything else is refused with exit 1 and no state change.

Usage
-----
    workflow_stack.py [--repo ROOT] validate [--stacks DIR] [--registry PATH]
    workflow_stack.py [--repo ROOT] list     [--stacks DIR] [--registry PATH]
    workflow_stack.py [--repo ROOT] plan     --stack ID [--stacks DIR] [--registry PATH]
    workflow_stack.py [--repo ROOT] check    --stack ID [--now TS] [--stacks DIR] [--registry PATH] [--state-dir DIR]
    workflow_stack.py [--repo ROOT] record   --stack ID --results FILE [--now TS] [--stacks DIR] [--registry PATH] [--state-dir DIR]
    workflow_stack.py [--repo ROOT] state    --stack ID [--state-dir DIR]
    workflow_stack.py --self-test

Exit codes: validate 0 valid / 1 invalid / 2 usage; list and plan 0 ok /
1 invalid or unknown / 2 usage; check 0 allowed / 3 breaker open / 1 error /
2 usage; record 0 recorded / 3 refused (breaker open, nothing written) /
1 invalid / 2 usage; state 0 ok / 1 invalid / 2 usage. Result JSON goes to
stdout, error JSON to stderr, never a traceback. --self-test 0 pass / 1 fail.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import re
import sys
import tempfile
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any, TypeGuard

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import fsio  # noqa: E402

__all__ = [
    "StackError",
    "STACKS_REL",
    "REGISTRY_REL",
    "STATE_REL",
    "validate_stack",
    "load_stacks",
    "build_plan",
    "plan_stack",
    "parse_time",
    "format_time",
    "initial_state",
    "breaker_path",
    "validate_breaker_state",
    "load_breaker",
    "save_breaker",
    "check_breaker",
    "validate_results",
    "apply_results",
    "self_test",
    "main",
]

SCRIPT_DIR = Path(__file__).resolve().parent
STACKS_REL = Path("omp-plugin/stacks")
REGISTRY_REL = Path("omp-plugin/registry/tools.json")
STATE_REL = Path(".gsd/workflow-stacks")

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
BREAKER_SCHEMA_VERSION = 1
TIME_FMT = "%Y-%m-%dT%H:%M:%SZ"
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_BREAKER_STATES = ("closed", "open", "half_open")
_BREAKER_STATE_KEYS = ("schema_version", "stack", "state",
                       "consecutive_failures", "opened_at", "trips", "closes",
                       "last_run_at", "last_outcome")
OUTCOMES = ("pass", "fail")
MAX_EVIDENCE_LEN = 500
MAX_RESULT_RUN_ID_LEN = 100

KINDS = ("gsd-workflow", "pstack-playbook", "cursor-skill",
         "superpowers-skill")
_TOP_KEYS = ("schema_version", "id", "title", "goal", "when", "steps",
             "breaker", "resources")
_STEP_KEYS = ("tool", "role")
_STEP_OPTIONAL = ("lanes",)
MAX_LANES = 9
_BREAKER_KEYS = ("failure_threshold", "cooldown_seconds")
_RESOURCE_KEYS = ("kind", "path")

_TR: ModuleType | None = None
_SP: ModuleType | None = None


class StackError(Exception):
    """A stack request violates the contract or the stack set is unusable."""


# ---------------------------------------------------------------------------
# Registry loading (sibling module, stdlib only)
# ---------------------------------------------------------------------------

def _tool_registry() -> ModuleType:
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


def _superpowers() -> ModuleType:
    global _SP
    if _SP is None:
        path = SCRIPT_DIR / "superpowers_overlay.py"
        spec = importlib.util.spec_from_file_location(
            "workflow_stack_superpowers_overlay", path)
        if spec is None or spec.loader is None:
            raise StackError(f"superpowers_overlay.py not loadable from {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _SP = module
    return _SP


def _tools(repo: Path, registry_path: Path | None) -> dict[str, dict[str, Any]]:
    registry = (Path(registry_path) if registry_path is not None
                else repo / REGISTRY_REL)
    module = _tool_registry()
    try:
        loaded = module.load_registry(registry)
    except ValueError as exc:
        raise StackError(str(exc)) from None
    tools: dict[str, dict[str, Any]] = module.tools_by_name(loaded)
    return tools


# ---------------------------------------------------------------------------
# Validation (pure)
# ---------------------------------------------------------------------------

def _is_int(value: Any) -> TypeGuard[int]:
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
    if kind == "superpowers-skill":
        return (path.startswith("superpowers/skills/")
                and path.endswith("/SKILL.md"))
    return False


def _declares_leg(tool: dict[str, Any]) -> bool:
    verification = tool.get("verification")
    if not isinstance(verification, dict):
        return False
    if verification.get("playbooks") or verification.get("artefacts"):
        return True
    ww_task = verification.get("ww_task")
    return isinstance(ww_task, str) and bool(ww_task.strip())


def _check_lanes(lanes: Any, where: str, index: int, seen: dict[str, int],
                 tools: dict[str, dict[str, Any]], repo: Path, errors: list[str]) -> None:
    """Validate one step's parallel lanes (each a distinct, bindable tool)."""
    if not isinstance(lanes, list) or not 1 <= len(lanes) <= MAX_LANES:
        errors.append(
            f"{where}.lanes: must be a list of 1..{MAX_LANES} tool names")
        return
    for lane_index, name in enumerate(lanes):
        label = f"{where}.lanes[{lane_index}]"
        if not isinstance(name, str) or not name:
            errors.append(f"{label}: must be a non-empty tool name")
        elif name not in tools:
            errors.append(f"{label}: unknown tool '{name}'")
        elif name in seen:
            errors.append(
                f"{label}: duplicate tool '{name}' (also steps[{seen[name]}])")
        else:
            seen[name] = index
            tool = tools[name]
            playbooks = (tool.get("verification") or {}).get("playbooks") or []
            if not any("/playbooks/" in path for path in playbooks):
                errors.append(
                    f"{label}: tool '{name}' owns no steps-playbook workbook")
            for playbook in playbooks:
                if not _resolves(repo, playbook):
                    errors.append(f"{label}: playbook '{playbook}' does not resolve")


def validate_stack(stack: Any, *, stem: str, repo: Path,
                   tools: dict[str, dict[str, Any]]) -> list[str]:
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
                extra_keys = sorted(set(step) - set(_STEP_KEYS)
                                    - set(_STEP_OPTIONAL))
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
                if "lanes" in step:
                    _check_lanes(step["lanes"], where, index, seen, tools,
                                 repo, errors)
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
                registry_path: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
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
    stacks: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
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


def build_plan(stack: dict[str, Any], tools: dict[str, dict[str, Any]],
               overlay: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve one validated stack to its ordered plan (deterministic).

    ``overlay`` is a loaded Superpowers overlay (or None): a step or lane it
    applies to lists the worker skills its brief will carry under
    ``superpowers``; with no overlay the plan shape is unchanged.
    """
    skills_for = _superpowers().skills_for
    steps = []
    for index, step in enumerate(stack["steps"], start=1):
        tool = tools[step["tool"]]
        verification = tool.get("verification") or {}
        row: dict[str, Any] = {
            "index": index,
            "tool": step["tool"],
            "role": step["role"],
            "workflow": tool.get("workflow"),
            "state_dir": tool.get("state_dir"),
            "workbooks": list(verification.get("playbooks") or []),
            "artefacts": list(verification.get("artefacts") or []),
            "ww_task": verification.get("ww_task"),
        }
        if "lanes" in step:
            row["lanes"] = [{
                "tool": name, "workflow": tools[name].get("workflow"),
                "state_dir": tools[name].get("state_dir"),
                "workbooks": list((tools[name].get("verification") or {})
                                  .get("playbooks") or []),
            } for name in step["lanes"]]
            for lane in row["lanes"]:
                applied = skills_for(overlay, lane["tool"])
                if applied:
                    lane["superpowers"] = applied
        applied = skills_for(overlay, step["tool"])
        if applied:
            row["superpowers"] = applied
        steps.append(row)
    return {
        "stack": {key: stack[key] for key in ("id", "title", "goal", "when")},
        "steps": steps,
        "breaker": dict(stack["breaker"]),
        "resources": [dict(resource) for resource in stack["resources"]],
    }


def plan_stack(repo: Path, stack_id: str, stacks_dir: Path | None = None,
               registry_path: Path | None = None) -> dict[str, Any]:
    """Resolve one stack; raise StackError when unknown or the set is invalid."""
    stacks, errors = load_stacks(repo, stacks_dir, registry_path)
    if errors:
        details = "; ".join(
            f"{entry['stack']}: {entry['error']}" for entry in errors)
        raise StackError(f"stack set invalid: {details}")
    match = next((stack for stack in stacks if stack["id"] == stack_id), None)
    if match is None:
        raise StackError(f"unknown stack {stack_id!r}")
    sp = _superpowers()
    try:
        overlay, warnings = sp.load(repo)
    except sp.OverlayError as exc:
        raise StackError(str(exc)) from None
    plan = build_plan(match, _tools(repo, registry_path), overlay)
    if warnings:
        plan["warnings"] = warnings
    return plan


# ---------------------------------------------------------------------------
# Circuit breaker (state file + pure transitions)
# ---------------------------------------------------------------------------

def parse_time(text: Any) -> datetime:
    """Parse a strict UTC timestamp (YYYY-MM-DDTHH:MM:SSZ); raise StackError."""
    if not isinstance(text, str) or not TIME_RE.match(text):
        raise StackError(f"time must be UTC YYYY-MM-DDTHH:MM:SSZ, got {text!r}")
    try:
        return datetime.strptime(text, TIME_FMT).replace(tzinfo=timezone.utc)
    except ValueError:
        raise StackError(f"invalid UTC time: {text!r}") from None


def format_time(value: datetime) -> str:
    return value.strftime(TIME_FMT)


def initial_state(stack_id: str) -> dict[str, Any]:
    """The breaker state before any run has been recorded."""
    return {
        "schema_version": BREAKER_SCHEMA_VERSION,
        "stack": stack_id,
        "state": "closed",
        "consecutive_failures": 0,
        "opened_at": None,
        "trips": 0,
        "closes": 0,
        "last_run_at": None,
        "last_outcome": None,
    }


def breaker_path(state_dir: Path, stack_id: str) -> Path:
    if (not isinstance(stack_id, str) or not STACK_ID_RE.match(stack_id)
            or len(stack_id) > MAX_ID_LEN):
        raise StackError(f"invalid stack id {stack_id!r}")
    return Path(state_dir) / stack_id / "breaker.json"


def validate_breaker_state(state: Any, stack_id: str) -> list[str]:
    """Return every problem with a stored breaker state ([] = valid)."""
    if not isinstance(state, dict):
        return ["breaker state: must be a JSON object"]
    errors: list[str] = []
    extra = sorted(set(state) - set(_BREAKER_STATE_KEYS))
    if extra:
        errors.append(f"breaker state: unknown key(s): {', '.join(extra)}")
    for key in _BREAKER_STATE_KEYS:
        if key not in state:
            errors.append(f"breaker state: missing '{key}'")
    if "schema_version" in state:
        if (not _is_int(state["schema_version"])
                or state["schema_version"] != BREAKER_SCHEMA_VERSION):
            errors.append(
                f"breaker state: schema_version must be {BREAKER_SCHEMA_VERSION}")
    if "stack" in state and state["stack"] != stack_id:
        errors.append(f"breaker state: stack must be '{stack_id}'")
    if "state" in state and state["state"] not in _BREAKER_STATES:
        errors.append(
            f"breaker state: state must be one of {', '.join(_BREAKER_STATES)}")
    for key in ("consecutive_failures", "trips", "closes"):
        if key in state and (not _is_int(state[key]) or state[key] < 0):
            errors.append(f"breaker state: {key} must be an integer >= 0")
    for key in ("opened_at", "last_run_at"):
        value = state.get(key)
        if value is not None:
            try:
                parse_time(value)
            except StackError:
                errors.append(
                    f"breaker state: {key} must be null or a UTC timestamp")
    last_outcome = state.get("last_outcome")
    if last_outcome is not None and last_outcome not in OUTCOMES:
        errors.append(
            "breaker state: last_outcome must be null, 'pass' or 'fail'")
    if state.get("state") == "open" and not isinstance(state.get("opened_at"), str):
        errors.append("breaker state: an open breaker needs opened_at")
    return errors


def _contained_path(state_dir: Path, stack_id: str) -> Path:
    """:func:`breaker_path`, refused when it escapes ``state_dir`` or is a symlink."""
    path = breaker_path(state_dir, stack_id)
    root = Path(state_dir).resolve()
    try:
        path.parent.resolve().relative_to(root)
    except ValueError:
        raise StackError(
            f"breaker state escapes the state directory: {path}") from None
    if path.is_symlink():
        raise StackError(f"breaker state path is a symlink: {path}")
    return path


@contextlib.contextmanager
def _breaker_lock(state_dir: Path, stack_id: str) -> Iterator[None]:
    """Serialise one stack's load/apply/save across processes."""
    lock = _contained_path(state_dir, stack_id).with_name("breaker.lock")
    try:  # fsio.locked refuses a symlinked lock file (O_NOFOLLOW)
        with fsio.locked(lock):
            yield
    except OSError as exc:
        raise StackError(f"breaker state unwritable: {exc}") from None


def load_breaker(state_dir: Path, stack_id: str) -> dict[str, Any]:
    """Read one breaker state file; missing means the initial closed state."""
    path = _contained_path(state_dir, stack_id)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return initial_state(stack_id)
    except OSError as exc:
        raise StackError(f"breaker state unreadable: {exc}") from None
    try:
        state: dict[str, Any] = json.loads(raw)
    except ValueError as exc:
        raise StackError(f"breaker state is not valid JSON: {exc}") from None
    problems = validate_breaker_state(state, stack_id)
    if problems:
        raise StackError("breaker state invalid: " + "; ".join(problems))
    return state


def save_breaker(state_dir: Path, stack_id: str, state: dict[str, Any]) -> Path:
    """Write one breaker state file atomically (temp + fsync + os.replace)."""
    problems = validate_breaker_state(state, stack_id)
    if problems:
        raise StackError("breaker state invalid: " + "; ".join(problems))
    path = _contained_path(state_dir, stack_id)
    try:
        # Temp file, fsync, exact mode, os.replace; the temp is removed on error.
        fsio.atomic_write(
            path, json.dumps(state, indent=2, sort_keys=True) + "\n", mode=0o644)
    except OSError as exc:
        raise StackError(f"breaker state unwritable: {exc}") from None
    return path


def check_breaker(spec: dict[str, Any], state: dict[str, Any], now_text: str) -> dict[str, Any]:
    """Effective breaker admission at ``now_text`` (pure; writes nothing)."""
    now = parse_time(now_text)
    consecutive = state["consecutive_failures"]
    if state["state"] == "open":
        opened = parse_time(state["opened_at"])
        retry_at = opened + timedelta(seconds=spec["cooldown_seconds"])
        if now >= retry_at:
            return {"allowed": True, "probe": True, "state": "half_open",
                    "retry_at": None, "consecutive_failures": consecutive}
        return {"allowed": False, "probe": False, "state": "open",
                "retry_at": format_time(retry_at),
                "consecutive_failures": consecutive}
    if state["state"] == "half_open":
        return {"allowed": True, "probe": True, "state": "half_open",
                "retry_at": None, "consecutive_failures": consecutive}
    return {"allowed": True, "probe": False, "state": "closed",
            "retry_at": None, "consecutive_failures": consecutive}


def validate_results(stack: dict[str, Any], results: Any) -> list[dict[str, Any]]:
    """Validate one run result against ``stack``; return the cleaned steps."""
    if not isinstance(results, dict):
        raise StackError("results: must be a JSON object")
    extra = sorted(set(results) - {"stack", "steps"})
    if extra:
        raise StackError(f"results: unknown key(s): {', '.join(extra)}")
    if "stack" in results and results["stack"] != stack["id"]:
        raise StackError(f"results.stack: must be '{stack['id']}'")
    raw_steps = results.get("steps")
    total = len(stack["steps"])
    if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= total:
        raise StackError(
            f"results.steps: must be a non-empty list of at most {total} steps")
    cleaned: list[dict[str, Any]] = []
    for position, item in enumerate(raw_steps):
        where = f"results.steps[{position}]"
        if not isinstance(item, dict):
            raise StackError(f"{where}: must be an object")
        extra_item = sorted(set(item) - {"index", "tool", "ok", "evidence", "run_id"})
        if extra_item:
            raise StackError(f"{where}: unknown key(s): {', '.join(extra_item)}")
        for key in ("index", "tool", "ok"):
            if key not in item:
                raise StackError(f"{where}: missing '{key}'")
        index = item["index"]
        if not _is_int(index) or index != position + 1:
            raise StackError(f"{where}.index: must be {position + 1}")
        expected = stack["steps"][position]["tool"]
        if item["tool"] != expected:
            raise StackError(f"{where}.tool: must be '{expected}'")
        if not isinstance(item["ok"], bool):
            raise StackError(f"{where}.ok: must be a boolean")
        entry: dict[str, Any] = {"index": index, "tool": item["tool"], "ok": item["ok"]}
        if item.get("evidence") is not None:
            evidence = item["evidence"]
            if not isinstance(evidence, str) or len(evidence) > MAX_EVIDENCE_LEN:
                raise StackError(
                    f"{where}.evidence: must be a string of at most "
                    f"{MAX_EVIDENCE_LEN} characters")
            entry["evidence"] = evidence
        if item.get("run_id") is not None:
            run_id = item["run_id"]
            if (not isinstance(run_id, str) or not run_id
                    or len(run_id) > MAX_RESULT_RUN_ID_LEN):
                raise StackError(
                    f"{where}.run_id: must be a string of 1.."
                    f"{MAX_RESULT_RUN_ID_LEN} characters")
            entry["run_id"] = run_id
        cleaned.append(entry)
    for position, step in enumerate(cleaned[:-1]):
        if not step["ok"]:
            raise StackError(
                f"results.steps[{position}].ok: false before the last step; "
                "a stack stops at the first failure")
    if cleaned[-1]["ok"] and len(cleaned) < total:
        raise StackError(
            f"results.steps: run is incomplete ({len(cleaned)} of {total} "
            "steps and no failure)")
    return cleaned


def apply_results(spec: dict[str, Any], state: dict[str, Any], stack: dict[str, Any],
                  steps: list[dict[str, Any]],
                  now_text: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply one validated run to the breaker; return (new_state, verdict).

    The caller persists ``new_state`` only when the verdict is admitted; a
    refused run returns the unchanged state.
    """
    parsed_now = parse_time(now_text)
    check = check_breaker(spec, state, now_text)
    verdict: dict[str, Any]
    if not check["allowed"]:
        verdict = {
            "stack": stack["id"], "admitted": False, "probe": False,
            "state": state["state"],
            "consecutive_failures": state["consecutive_failures"],
            "trips": state["trips"], "closes": state["closes"],
            "retry_at": check["retry_at"],
        }
        return dict(state), verdict
    total = len(stack["steps"])
    passed = len(steps) == total and all(step["ok"] for step in steps)
    probe = check["probe"]
    new = dict(state)
    if passed:
        if probe:
            new["closes"] = state["closes"] + 1
        new["state"] = "closed"
        new["consecutive_failures"] = 0
        new["opened_at"] = None
    else:
        failures = state["consecutive_failures"] + 1
        new["consecutive_failures"] = failures
        if probe or failures >= spec["failure_threshold"]:
            new["state"] = "open"
            new["opened_at"] = format_time(parsed_now)
            new["trips"] = state["trips"] + 1
        else:
            new["state"] = "closed"
            new["opened_at"] = None
    new["last_run_at"] = format_time(parsed_now)
    new["last_outcome"] = "pass" if passed else "fail"
    retry_at = None
    if new["state"] == "open":
        retry_at = format_time(
            parsed_now + timedelta(seconds=spec["cooldown_seconds"]))
    verdict = {
        "stack": stack["id"], "admitted": True, "probe": probe,
        "passed": passed, "outcome": new["last_outcome"],
        "state": new["state"],
        "consecutive_failures": new["consecutive_failures"],
        "trips": new["trips"], "closes": new["closes"],
        "opened_at": new["opened_at"], "retry_at": retry_at,
    }
    return new, verdict


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _error(message: str) -> None:
    print(json.dumps({"error": message}, sort_keys=True), file=sys.stderr)


def _out(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def _stack_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--stacks", default=None,
                        help="stacks directory (default: <repo>/omp-plugin/stacks)")
    parser.add_argument("--registry", default=None,
                        help="registry path (default: <repo>/omp-plugin/registry/tools.json)")


def _state_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--state-dir", default=None,
                        help="breaker state directory (default: <repo>/.gsd/workflow-stacks)")


def _state_dir(repo: Path, value: str | None) -> Path:
    return Path(value).resolve() if value else repo / STATE_REL


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture_tool(name: str, playbook: str) -> dict[str, Any]:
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

        def errors_for(candidate: dict[str, Any]) -> list[str]:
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

        # -- circuit breaker drills -------------------------------------
        resolved = plan_stack(repo, "alpha-stack")
        spec = resolved["breaker"]
        state_dir = repo / STATE_REL
        stack_view = {"id": "alpha-stack", "steps": resolved["steps"]}
        passed = [{"index": 1, "tool": "alpha-tool", "ok": True},
                  {"index": 2, "tool": "beta-tool", "ok": True}]
        failed = [{"index": 1, "tool": "alpha-tool", "ok": True},
                  {"index": 2, "tool": "beta-tool", "ok": False}]

        state = load_breaker(state_dir, "alpha-stack")
        check(state["state"] == "closed", "initial breaker state is closed")
        check(check_breaker(spec, state, "2026-12-16T12:00:00Z")["allowed"],
              "closed breaker admits a run")

        state2, verdict = apply_results(spec, state, stack_view, passed,
                                        "2026-12-16T12:00:00Z")
        save_breaker(state_dir, "alpha-stack", state2)
        check(verdict["admitted"] and state2["state"] == "closed",
              "passing run keeps the breaker closed")

        state3, verdict = apply_results(spec, state2, stack_view, failed,
                                        "2026-12-16T12:01:00Z")
        save_breaker(state_dir, "alpha-stack", state3)
        check(state3["state"] == "closed" and state3["consecutive_failures"] == 1,
              "first failure below threshold keeps it closed")

        state4, verdict = apply_results(spec, state3, stack_view, failed,
                                        "2026-12-16T12:02:00Z")
        save_breaker(state_dir, "alpha-stack", state4)
        check(state4["state"] == "open" and state4["trips"] == 1
              and verdict["retry_at"] == "2026-12-16T12:03:00Z",
              "threshold opens the breaker with a retry time")

        refused_state, verdict = apply_results(
            spec, state4, stack_view, passed, "2026-12-16T12:02:30Z")
        check(not verdict["admitted"] and refused_state == state4,
              "open breaker refuses and leaves the state unchanged")

        probe_state, verdict = apply_results(
            spec, state4, stack_view, passed, "2026-12-16T12:03:00Z")
        check(verdict["probe"] and probe_state["state"] == "closed"
              and probe_state["closes"] == 1,
              "probe after cooldown closes on success")

        reopened, verdict = apply_results(
            spec, state4, stack_view, failed, "2026-12-16T12:03:00Z")
        check(verdict["probe"] and reopened["state"] == "open"
              and reopened["trips"] == 2,
              "probe failure reopens the breaker")

        loaded = load_breaker(state_dir, "alpha-stack")
        check(loaded == state4, "breaker state round-trips through disk")

        try:
            validate_results(stack_view, {"steps": passed[:1]})
            check(False, "incomplete passing run rejected")
        except StackError:
            check(True, "incomplete passing run rejected")

        try:
            validate_results(stack_view, {"steps": [
                {"index": 1, "tool": "alpha-tool", "ok": False},
                {"index": 2, "tool": "beta-tool", "ok": True}]})
            check(False, "failure before the last step rejected")
        except StackError:
            check(True, "failure before the last step rejected")

        cleaned = validate_results(stack_view, {"stack": "alpha-stack",
                                                "steps": failed})
        check(len(cleaned) == 2 and cleaned[-1]["ok"] is False,
              "fail-fast prefix validates")

    if failures:
        print("SELF-TEST FAIL")
        for failure in failures:
            print(f"  {failure}")
        return 1
    print(f"SELF-TEST OK ({checks} checks)")
    return 0


def utc_now() -> str:
    """Current UTC time in the CLI timestamp format (YYYY-MM-DDTHH:MM:SSZ)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    plan_parser = sub.add_parser("plan", help="print the resolved plan for one stack")
    plan_parser.add_argument("--stack", required=True)
    _stack_args(plan_parser)
    check = sub.add_parser(
        "check", help="report whether the breaker admits a run now (read-only)")
    check.add_argument("--stack", required=True)
    check.add_argument("--now", default=None, help="UTC timestamp YYYY-MM-DDTHH:MM:SSZ (default: current UTC)")
    _stack_args(check)
    _state_arg(check)
    record = sub.add_parser("record", help="apply one run result to the breaker")
    record.add_argument("--stack", required=True)
    record.add_argument("--results", required=True, help="run result JSON file")
    record.add_argument("--now", default=None, help="UTC timestamp YYYY-MM-DDTHH:MM:SSZ (default: current UTC)")
    _stack_args(record)
    _state_arg(record)
    state_parser = sub.add_parser("state", help="print the stored breaker state for one stack")
    state_parser.add_argument("--stack", required=True)
    _state_arg(state_parser)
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
    stacks_dir = (Path(args.stacks) if getattr(args, "stacks", None)
                  else None)
    registry = (Path(args.registry) if getattr(args, "registry", None)
                else None)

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

    if args.command == "check":
        if args.now is None:
            args.now = utc_now()
        try:
            parse_time(args.now)
        except StackError as exc:
            _error(str(exc))
            return 2
        try:
            plan = plan_stack(repo, args.stack, stacks_dir, registry)
            state_dir = _state_dir(repo, args.state_dir)
            state = load_breaker(state_dir, args.stack)
            result = check_breaker(plan["breaker"], state, args.now)
        except StackError as exc:
            _error(str(exc))
            return 1
        _out({"stack": args.stack, **result})
        return 0 if result["allowed"] else 3

    if args.command == "record":
        if args.now is None:
            args.now = utc_now()
        try:
            parse_time(args.now)
        except StackError as exc:
            _error(str(exc))
            return 2
        try:
            plan = plan_stack(repo, args.stack, stacks_dir, registry)
            try:
                raw = Path(args.results).read_text(encoding="utf-8")
            except OSError as exc:
                raise StackError(f"results file unreadable: {exc}") from None
            try:
                results = json.loads(raw)
            except ValueError as exc:
                raise StackError(
                    f"results file is not valid JSON: {exc}") from None
            stack_view = {"id": args.stack, "steps": plan["steps"]}
            steps = validate_results(stack_view, results)
            state_dir = _state_dir(repo, args.state_dir)
            with _breaker_lock(state_dir, args.stack):
                state = load_breaker(state_dir, args.stack)
                new_state, verdict = apply_results(
                    plan["breaker"], state, stack_view, steps, args.now)
                if verdict["admitted"]:
                    save_breaker(state_dir, args.stack, new_state)
        except StackError as exc:
            _error(str(exc))
            return 1
        _out(verdict)
        return 0 if verdict["admitted"] else 3

    if args.command == "state":
        try:
            state_dir = _state_dir(repo, args.state_dir)
            state = load_breaker(state_dir, args.stack)
        except StackError as exc:
            _error(str(exc))
            return 1
        _out({
            "stack": args.stack,
            "state": state["state"],
            "consecutive_failures": state["consecutive_failures"],
            "opened_at": state["opened_at"],
            "trips": state["trips"],
            "closes": state["closes"],
            "last_run_at": state["last_run_at"],
            "last_outcome": state["last_outcome"],
        })
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
