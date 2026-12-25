"""Read-only bridge from Core's ``/dispatch`` registry to the omp-plugin chain.

Registers the subcommands ``tools``, ``route``, ``runs``, ``run-tree``,
``events``, ``trace``, ``fanout-plan``, ``stacks``, ``stack-plan`` and
``stack-breaker`` and ``stack-breakers``; the pool subcommands live in
:mod:`core_app.bridge_pool`. Each requires the bearer token and receives the
application :class:`~core_app.config.Config` (for ``repo_root``).

The bridge never creates a run, never writes under ``.gsd`` and never runs a
script as a subprocess: the ``omp-plugin/scripts`` modules are loaded in
process by file path (the way those scripts load each other), lazily per
subcommand, under module names unique to the repo root, and cached per
(resolved root, script name) -- so one missing or broken script returns 503
(naming it) only for the subcommands that need it. No caller-supplied path
reaches a library; run ids are validated by ``dispatch_events``.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
import threading
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Dict, NoReturn, Optional, Tuple, cast, overload

from core_app import dispatch as _dispatch
from core_app.dispatch import SubcommandError

__all__ = ["register"]

logger = logging.getLogger(__name__)

_KINDS = ("gsd", "swarm", "task")

_MAX_PROMPT = 8000
_MAX_TOOL = 100
_MAX_STACK = 64
_RUNS_DEFAULT, _RUNS_MAX = 50, 200
_EVENTS_DEFAULT, _EVENTS_MAX = 200, 500
_TRACE_MAX = 200
_FANOUT_MAX_BYTES = 64 * 1024
_FANOUT_MAX_UNITS = 100

_LOCK = threading.Lock()
_MODULES: Dict[Tuple[Path, str], Any] = {}
_PREFIXES: Dict[Path, str] = {}
_ROOT_SEQ = 0


def _unavailable(detail: str) -> SubcommandError:
    return SubcommandError(503, "bridge_unavailable", detail)


def _bad(detail: str) -> SubcommandError:
    return SubcommandError(400, "invalid_request", detail)


def _not_found(detail: str = "no readable event log for run") -> SubcommandError:
    return SubcommandError(404, "run_not_found", detail)


# --------------------------------------------------------------------------
# Library loading
# --------------------------------------------------------------------------

def _load_by_path(unique: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(unique, path)
    if spec is None or spec.loader is None:
        raise ImportError("not loadable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(unique, None)
        raise
    return module


def _libs(config: Any, needed: Tuple[str, ...]) -> Tuple[Path, SimpleNamespace]:
    """Load only ``needed`` scripts for ``config``'s repo root, or raise 503.

    Each script is cached per ``(resolved repo root, script name)`` on success
    only, so a broken script fails just the subcommands that request it and a
    repair is picked up on the next call.
    """
    global _ROOT_SEQ
    repo = Path(config.resolved_repo_root()).resolve()
    with _LOCK:
        scripts = repo / "omp-plugin" / "scripts"
        loaded = {}
        for name in needed:
            cached = _MODULES.get((repo, name))
            if cached is not None:
                loaded[name] = cached
                continue
            if not scripts.is_dir():
                raise _unavailable("omp-plugin/scripts not found under repo root")
            path = scripts / (name + ".py")
            if not path.is_file():
                raise _unavailable("failed to load omp-plugin script %s.py" % name)
            prefix = _PREFIXES.get(repo)
            if prefix is None:
                _ROOT_SEQ += 1
                prefix = "core_bridge_%d_" % _ROOT_SEQ
                _PREFIXES[repo] = prefix
            unique = prefix + name
            try:
                module = _load_by_path(unique, path)
            except (Exception, SystemExit):
                logger.exception("failed to load omp-plugin script %s", path)
                sys.modules.pop(unique, None)
                raise _unavailable(
                    "failed to load omp-plugin script %s.py" % name) from None
            _MODULES[(repo, name)] = module
            loaded[name] = module
        return repo, SimpleNamespace(**loaded)


# --------------------------------------------------------------------------
# Argument validation
# --------------------------------------------------------------------------

def _args(args: Any) -> Dict[str, Any]:
    if args is None:
        return {}
    if not isinstance(args, dict):
        raise _bad("args must be an object")
    return args


def _opt(args: Dict[str, Any], key: str) -> Any:
    value = args.get(key)
    return value


def _opt_str(args: Dict[str, Any], key: str, max_len: int) -> Optional[str]:
    value = _opt(args, key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _bad("%s must be a string" % key)
    if not value or len(value) > max_len:
        raise _bad("%s must be 1..%d characters" % (key, max_len))
    return value


@overload
def _opt_int(args: Dict[str, Any], key: str, lo: int, hi: Optional[int], default: int) -> int: ...
@overload
def _opt_int(args: Dict[str, Any], key: str, lo: int, hi: Optional[int], default: None) -> Optional[int]: ...
def _opt_int(args: Dict[str, Any], key: str, lo: int, hi: Optional[int], default: Optional[int]) -> Optional[int]:
    value = _opt(args, key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise _bad("%s must be an integer" % key)
    if value < lo or (hi is not None and value > hi):
        raise _bad(
            "%s must be >= %d" % (key, lo)
            if hi is None
            else "%s must be between %d and %d" % (key, lo, hi)
        )
    number: int = value
    return number


def _opt_bool(args: Dict[str, Any], key: str) -> bool:
    value = _opt(args, key)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise _bad("%s must be a boolean" % key)
    return value


def _run_id(args: Dict[str, Any], mods: SimpleNamespace, repo: Path, required: bool) -> str:
    value = _opt(args, "run_id")
    if value is None:
        if required:
            raise _bad("run_id is required")
        latest: list[str] = mods.dispatch_events.list_runs(repo, 1)
        if not latest:
            raise _not_found("no runs recorded")
        return latest[0]
    if not isinstance(value, str) or mods.dispatch_events.log_path(repo, value) is None:
        raise _bad("run_id is not a valid run id")
    return value


def _plain(value: Any) -> Any:
    """JSON round-trip so the response holds only plain JSON data."""
    return json.loads(json.dumps(value, default=str))


def _read_run(mods: SimpleNamespace, repo: Path, run_id: str) -> Dict[str, Any]:
    data: Dict[str, Any] = mods.dispatch_events.read_log(repo, run_id)
    if data.get("error") or not data.get("exists"):
        raise _not_found()
    return data


# --------------------------------------------------------------------------
# Handlers
# --------------------------------------------------------------------------

def _registry(repo: Path, mods: SimpleNamespace) -> Dict[str, Any]:
    try:
        registry: Dict[str, Any] = mods.tool_registry.load_registry(
            mods.tool_registry.default_registry_path(repo))
        return registry
    except ValueError:
        raise _unavailable("tool registry unreadable or invalid") from None


def _tools(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    kind = _opt(args, "kind")
    if kind is not None and (not isinstance(kind, str) or kind not in _KINDS):
        raise _bad("kind must be one of: %s" % ", ".join(_KINDS))
    repo, mods = _libs(config, ("tool_registry",))
    registry = _registry(repo, mods)
    rows = []
    for tool in registry["tools"]:
        if kind is not None and tool.get("kind") != kind:
            continue
        rows.append(
            {
                "name": tool["name"],
                "suite_entry": tool.get("suite_entry"),
                "kind": tool.get("kind"),
                "coverage": tool.get("coverage"),
                "workflow": tool.get("workflow"),
                "playbooks": len((tool.get("verification") or {}).get("playbooks") or []),
            }
        )
    rows.sort(key=lambda row: row["name"])
    return {"count": len(rows), "tools": rows}


def _route(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    prompt = _opt(args, "prompt")
    if prompt is None:
        raise _bad("prompt is required")
    prompt = _opt_str(args, "prompt", _MAX_PROMPT)
    tool = _opt_str(args, "tool", _MAX_TOOL)
    strict = _opt_bool(args, "strict_first_token")
    repo, mods = _libs(config, ("tool_registry", "runner"))
    registry = _registry(repo, mods)
    try:
        selection = mods.runner.select_tool(registry, prompt, tool, strict)
    except mods.runner.RunnerError as exc:
        raise _bad(str(exc)) from None
    selection = _plain(selection)
    warnings = selection.get("warnings")
    return {"selection": selection, "warnings": warnings if isinstance(warnings, list) else []}


def _runs(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    limit = _opt_int(args, "limit", 1, _RUNS_MAX, _RUNS_DEFAULT)
    repo, mods = _libs(config, ("dispatch_events",))
    runs = mods.dispatch_events.list_runs(repo, limit)
    return {"runs": [{"run_id": run_id} for run_id in runs], "latest": runs[0] if runs else None}


def _run_tree(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    repo, mods = _libs(config, ("dispatch_events", "dispatch_runtree"))
    run_id = _run_id(args, mods, repo, required=False)
    data = _read_run(mods, repo, run_id)
    model = mods.dispatch_events.reduce_events(
        run_id, data["events"], invalid_lines=data["invalid_lines"], read_error=data["error"]
    )
    return {
        "run_id": run_id,
        "state": model.get("state"),
        "model": _plain(model),
        "tree": _plain(mods.dispatch_runtree.build_tree(model)),
    }


def _events(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    since = _opt_int(args, "since", 0, None, 0)
    limit = _opt_int(args, "limit", 1, _EVENTS_MAX, _EVENTS_DEFAULT)
    repo, mods = _libs(config, ("dispatch_events",))
    run_id = _run_id(args, mods, repo, required=True)
    data = _read_run(mods, repo, run_id)
    invalid = int(data.get("invalid_lines") or 0)
    selected = []
    for event in data["events"]:
        seq = event.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int):
            invalid += 1
        elif seq > since:
            selected.append(event)
    selected.sort(key=lambda event: event["seq"])
    page = selected[:limit]
    return {
        "run_id": run_id,
        "events": _plain(page),
        "next_since": page[-1]["seq"] if page else since,
        "truncated": len(selected) > limit,
        "invalid_lines": invalid,
    }


def _trace(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    limit = _opt_int(args, "limit", 1, _TRACE_MAX, None)
    repo, mods = _libs(config, ("dispatch_trace",))
    if limit is None:
        limit = mods.dispatch_trace.DEFAULT_SELECTION_LIMIT
    trace: Dict[str, Any] = _plain(mods.dispatch_trace.collect(repo, None, limit))
    return trace


def _fanout_plan(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    assignment = _opt(args, "assignment")
    if assignment is None:
        raise _bad("assignment is required")
    if not isinstance(assignment, dict):
        raise _bad("assignment must be a JSON object")
    try:
        size = len(json.dumps(assignment).encode("utf-8"))
    except (TypeError, ValueError):
        raise _bad("assignment must be JSON data") from None
    if size > _FANOUT_MAX_BYTES:
        raise _bad("assignment must be at most %d bytes" % _FANOUT_MAX_BYTES)
    units = assignment.get("units")
    if isinstance(units, list) and len(units) > _FANOUT_MAX_UNITS:
        raise _bad("assignment.units must have at most %d units" % _FANOUT_MAX_UNITS)
    repo, mods = _libs(config, ("tool_registry", "fanout_dispatch"))
    registry = _registry(repo, mods)
    fanout = mods.fanout_dispatch
    try:
        code, payload = fanout.plan(repo, registry, assignment)
    except fanout.FanoutError as exc:
        raise _bad(str(exc)) from None
    return {"exit_code": code, "plan": _plain(payload)}


def _stacks(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    _args(args)
    repo, mods = _libs(config, ("workflow_stack",))
    ws = mods.workflow_stack
    stacks, errors = ws.load_stacks(repo)
    rows = [{
        "id": stack["id"],
        "title": stack["title"],
        "when": stack["when"],
        "steps": [step["tool"] for step in stack["steps"]],
        "breaker": dict(stack["breaker"]),
    } for stack in stacks]
    return {"ok": not errors, "count": len(rows), "stacks": rows,
            "errors": _plain(errors)}


def _stack_args(args: Dict[str, Any]) -> str:
    args = _args(args)
    name = _opt(args, "stack")
    if name is None:
        raise _bad("stack is required")
    return cast(str, _opt_str(args, "stack", _MAX_STACK))


def _raise_stack_error(exc: Exception) -> NoReturn:
    message = str(exc)
    if message.startswith("unknown stack"):
        raise SubcommandError(404, "stack_not_found", message)
    if message.startswith("time must be UTC") or message.startswith("invalid UTC time"):
        raise _bad(message)
    raise SubcommandError(503, "bridge_unavailable", message)


def _stack_plan(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    name = _stack_args(args)
    repo, mods = _libs(config, ("workflow_stack",))
    ws = mods.workflow_stack
    try:
        plan = ws.plan_stack(repo, name)
    except ws.StackError as exc:
        _raise_stack_error(exc)
    view: Dict[str, Any] = _plain(plan)
    return view


def _breaker_view(ws: Any, repo: Path, name: str, spec: Dict[str, Any],
                  now: Optional[str]) -> Dict[str, Any]:
    """Stored breaker summary, or the admission check when ``now`` is given."""
    state = ws.load_breaker(repo / ws.STATE_REL, name)
    view: Dict[str, Any]
    if now is not None:
        result = ws.check_breaker(spec, state, now)
        view = _plain({"stack": name, **result})
        return view
    view = _plain({
        "stack": name,
        "state": state["state"],
        "consecutive_failures": state["consecutive_failures"],
        "opened_at": state["opened_at"],
        "trips": state["trips"],
        "closes": state["closes"],
        "last_run_at": state["last_run_at"],
        "last_outcome": state["last_outcome"],
    })
    return view


def _stack_breaker(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    name = _stack_args(args)
    now = _opt(args, "now")
    if now is not None:
        now = _opt_str(args, "now", 32)
    repo, mods = _libs(config, ("workflow_stack",))
    ws = mods.workflow_stack
    try:
        plan = ws.plan_stack(repo, name)
        return _breaker_view(ws, repo, name, plan["breaker"], now)
    except ws.StackError as exc:
        _raise_stack_error(exc)


def _stack_breakers(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _args(args)
    now = _opt(args, "now")
    if now is not None:
        now = _opt_str(args, "now", 32)
    repo, mods = _libs(config, ("workflow_stack",))
    ws = mods.workflow_stack
    try:
        if now is not None:
            ws.parse_time(now)
        stacks, errors = ws.load_stacks(repo)
        if errors:
            raise SubcommandError(
                503, "bridge_unavailable", "; ".join(str(e) for e in errors))
        rows = [_breaker_view(ws, repo, stack["id"], stack["breaker"], now)
                for stack in stacks]
    except ws.StackError as exc:
        _raise_stack_error(exc)
    return {"count": len(rows), "stacks": rows}


def register() -> None:
    """Register the bridge subcommands (idempotent)."""
    for name, handler in (
        ("tools", _tools),
        ("route", _route),
        ("runs", _runs),
        ("run-tree", _run_tree),
        ("events", _events),
        ("trace", _trace),
        ("fanout-plan", _fanout_plan),
        ("stacks", _stacks),
        ("stack-plan", _stack_plan),
        ("stack-breaker", _stack_breaker),
        ("stack-breakers", _stack_breakers),
    ):
        _dispatch.register_subcommand(name, handler, auth=True, wants_config=True)
    from core_app import bridge_pool  # lazy: bridge_pool imports this module

    bridge_pool.register()
