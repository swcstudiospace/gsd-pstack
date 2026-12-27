"""Read-only workpool, memory-fabric and steering subcommands (phase 65).

Registered next to the base bridge subcommands: ``pools``, ``pool``,
``workpool-plan``, ``fabric``, ``fabric-brief``, ``steer`` and
``steer-history``, the read-only ``superpowers`` overlay view, and the v19
read-only v18 state views (``verify-state``, ``hitl-queue``,
``issue-sync``, ``pr-state``). All require the bearer token, receive the application
:class:`~core_app.config.Config` and obey the base bridge contract: no run is
created, nothing is written under ``.gsd`` and no script runs as a
subprocess; the ``omp-plugin/scripts`` modules load in process by file path
(through the base bridge's cache), so one missing script returns 503 only for
the subcommands that need it. ``steer`` is the pure decision function; it
never records (recording is the orchestrator's ``session_steer.py --record``).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Tuple

from core_app import bridge as _bridge
from core_app import dispatch as _dispatch
from core_app.dispatch import SubcommandError

__all__ = ["register"]

_POOL_ID_RE = re.compile(r"pool-[0-9a-f]{12}")
_JSON_MAX_BYTES = 64 * 1024
_PLAN_MAX_BYTES = 512 * 1024
_MAX_UNITS = 100
_POOLS_DEFAULT, _POOLS_MAX = 50, 200
_SCOPES_MAX = 5
_WORKBOOKS_MAX = 10
_SCOPE_MAX = 81
_ROLES_REL = ("omp-plugin", "registry", "swarm-roles.json")
_PHASE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")
# repo -> (registry, ranker): building a ranker re-executes the routing and
# fan-out modules (~150 ms), so it is redone only when the registry changes.
_ALTERNATIVES: Dict[Path, Tuple[Dict[str, Any], Callable[..., Any]]] = {}


def _plain_object(value: Any) -> Dict[str, Any]:
    """:func:`core_app.bridge._plain` for a value that is a JSON object."""
    plain: Dict[str, Any] = _bridge._plain(value)
    return plain


def _json_arg(args: Dict[str, Any], key: str, kind: type) -> Any:
    value = args.get(key)
    if value is None:
        return None
    if not isinstance(value, kind):
        raise _bridge._bad(
            "%s must be a%s %s"
            % (key, "n" if kind in (dict, list) and kind is not list else "", "JSON object" if kind is dict else "list")
        )
    try:
        size = len(json.dumps(value).encode("utf-8"))
    except (TypeError, ValueError, RecursionError):
        raise _bridge._bad("%s must be JSON data" % key) from None
    if size > _JSON_MAX_BYTES:
        raise _bridge._bad("%s must be at most %d bytes" % (key, _JSON_MAX_BYTES))
    return value


def _scope(args: Dict[str, Any]) -> str:
    value = _bridge._opt_str(args, "scope", _SCOPE_MAX)
    if value is None:
        raise _bridge._bad("scope is required")
    return value


def _pool_id(args: Dict[str, Any]) -> str:
    value = _bridge._opt_str(args, "pool_id", 32)
    if value is None:
        raise _bridge._bad("pool_id is required")
    if _POOL_ID_RE.fullmatch(value) is None:
        raise _bridge._bad("pool_id must look like pool-<12 hex>")
    return value


def _mods(config: Any, *names: str) -> Tuple[Path, SimpleNamespace]:
    return _bridge._libs(config, names)


def _read_plan(repo: Path, mods: SimpleNamespace, pool_id: str) -> Dict[str, Any]:
    path = mods.workpool_plan.pool_dir(repo, pool_id) / "plan.json"
    if path.is_symlink() or not path.is_file():
        raise SubcommandError(404, "pool_not_found", "no persisted plan for pool")
    try:
        if path.stat().st_size > _PLAN_MAX_BYTES:
            raise ValueError("too large")
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _bridge._unavailable("persisted pool plan unreadable") from None
    if not isinstance(plan, dict) or plan.get("pool_id") != pool_id or not isinstance(plan.get("units"), list):
        raise _bridge._unavailable("persisted pool plan is malformed")
    return plan


def _summary(plan: Dict[str, Any]) -> Dict[str, Any]:
    goal = plan.get("goal")
    return {
        "pool_id": plan["pool_id"],
        "goal": goal[:200] if isinstance(goal, str) else "",
        "pool_size": plan.get("pool_size"),
        "units": len(plan["units"]),
        "bound": plan.get("bound"),
        "parked": plan.get("parked"),
        "waves": len(plan.get("waves") or []),
    }


def _pools(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    limit = _bridge._opt_int(args, "limit", 1, _POOLS_MAX, _POOLS_DEFAULT)
    repo, mods = _mods(config, "workpool_plan")
    root = repo / ".gsd" / mods.workpool_plan.POOL_SUBDIR
    rows: List[Tuple[float, str, Dict[str, Any]]] = []
    invalid = 0
    if root.is_dir() and not root.is_symlink():
        for entry in root.iterdir():
            if _POOL_ID_RE.fullmatch(entry.name) is None or entry.is_symlink():
                continue
            try:
                plan = _read_plan(repo, mods, entry.name)
                mtime = (entry / "plan.json").stat().st_mtime
            except (SubcommandError, OSError):
                invalid += 1
                continue
            rows.append((mtime, entry.name, _summary(plan)))
    rows.sort(key=lambda row: (-row[0], row[1]))
    return {"count": len(rows), "invalid": invalid, "pools": [row[2] for row in rows[:limit]]}


def _pool(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    pool_id = _pool_id(args)
    repo, mods = _mods(config, "workpool_plan")
    return {"plan": _bridge._plain(_read_plan(repo, mods, pool_id))}


def _roles(repo: Path, mods: SimpleNamespace, registry: Dict[str, Any]) -> Dict[str, str]:
    names = set(mods.tool_registry.tools_by_name(registry))
    try:
        roles: Dict[str, str] = mods.workpool_plan.load_roles(repo.joinpath(*_ROLES_REL), names)
        return roles
    except mods.workpool_plan.PoolError:
        raise _bridge._unavailable("swarm roles unreadable or invalid") from None


def _workpool_plan(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    assignment = _json_arg(args, "assignment", dict)
    if assignment is None:
        raise _bridge._bad("assignment is required")
    units = assignment.get("units")
    if isinstance(units, list) and len(units) > _MAX_UNITS:
        raise _bridge._bad("assignment.units must have at most %d units" % _MAX_UNITS)
    repo, mods = _mods(config, "tool_registry", "workpool_plan")
    size = _bridge._opt_int(args, "pool_size", 1, mods.workpool_plan.POOL_MAX, mods.workpool_plan.POOL_DEFAULT)
    registry = _bridge._registry(repo, mods)
    roles = _roles(repo, mods, registry)
    try:
        code, plan = mods.workpool_plan.plan_pool(repo, registry, assignment, pool_size=size, roles=roles)
    except mods.workpool_plan.PoolError as exc:
        raise _bridge._bad(str(exc)) from None
    return {"exit_code": code, "plan": _bridge._plain(plan)}


def _fabric(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    scope = _scope(args)
    repo, mods = _mods(config, "memory_fabric")
    fabric = mods.memory_fabric
    try:
        return _plain_object(
            fabric.query(
                repo,
                scope,
                kind=_bridge._opt_str(args, "kind", 16),
                tool=_bridge._opt_str(args, "tool", 41),
                workbook=_bridge._opt_str(args, "workbook", 200),
                unit=_bridge._opt_str(args, "unit", 41),
                since=_bridge._opt_int(args, "since", 0, None, 0),
                limit=_bridge._opt_int(args, "limit", 1, fabric.QUERY_MAX, fabric.QUERY_DEFAULT),
            )
        )
    except fabric.FabricError as exc:
        raise _bridge._bad(str(exc)) from None


def _str_list(args: Dict[str, Any], key: str, limit: int, max_len: int) -> List[str]:
    value = args.get(key)
    if value is None:
        return []
    if (
        not isinstance(value, list)
        or len(value) > limit
        or not all(isinstance(v, str) and 0 < len(v) <= max_len for v in value)
    ):
        raise _bridge._bad("%s must be a list of at most %d short strings" % (key, limit))
    return value


def _fabric_brief(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    scopes = _str_list(args, "scopes", _SCOPES_MAX, _SCOPE_MAX)
    if not scopes:
        raise _bridge._bad("scopes is required")
    repo, mods = _mods(config, "memory_fabric")
    fabric = mods.memory_fabric
    try:
        out = fabric.brief(
            repo,
            scopes,
            tool=_bridge._opt_str(args, "tool", 41),
            workbooks=_str_list(args, "workbooks", _WORKBOOKS_MAX, 200),
            unit=_bridge._opt_str(args, "unit", 41),
            limit=_bridge._opt_int(args, "limit", 1, fabric.BRIEF_MAX, fabric.BRIEF_DEFAULT),
        )
    except fabric.FabricError as exc:
        raise _bridge._bad(str(exc)) from None
    return _plain_object(out)


def _alternatives(steer: Any, repo: Path, registry: Dict[str, Any]) -> Callable[..., Any]:
    cached = _ALTERNATIVES.get(repo)
    if cached is None or cached[0] != registry:
        cached = _ALTERNATIVES[repo] = (registry, steer.make_alternatives(repo, registry))
    return cached[1]


def _steer(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    scope = _scope(args)
    plan = _json_arg(args, "plan", dict)
    repo, mods = _mods(config, "tool_registry", "workpool_plan", "session_steer")
    if plan is None:
        plan = _read_plan(repo, mods, _pool_id(args))
    elif args.get("pool_id") is not None:
        raise _bridge._bad("give either plan or pool_id, not both")
    steer = mods.session_steer
    registry = _bridge._registry(repo, mods)
    try:
        return _plain_object(
            steer.steer(
                plan,
                _json_arg(args, "results", dict),
                scope=scope,
                breaker=_json_arg(args, "breaker", dict),
                overrides=_json_arg(args, "overrides", list),
                policy=_json_arg(args, "policy", dict),
                registry_tools=set(mods.tool_registry.tools_by_name(registry)),
                alternatives_for=_alternatives(steer, repo, registry),
            )
        )
    except (steer.SteerError, steer.fabric.FabricError) as exc:
        raise _bridge._bad(str(exc)) from None


def _steer_history(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    scope = _scope(args)
    repo, mods = _mods(config, "session_steer")
    steer = mods.session_steer
    try:
        return _plain_object(
            steer.explain(
                repo,
                scope,
                unit=_bridge._opt_str(args, "unit", 41),
                limit=_bridge._opt_int(args, "limit", 1, steer.fabric.QUERY_MAX, steer.fabric.QUERY_DEFAULT),
            )
        )
    except steer.fabric.FabricError as exc:
        raise _bridge._bad(str(exc)) from None


def _phase(args: Dict[str, Any]) -> str:
    value = _bridge._opt_str(args, "phase", 61)
    if value is None:
        raise _bridge._bad("phase is required")
    if _PHASE_KEY_RE.fullmatch(value) is None:
        raise _bridge._bad("phase must match %s" % _PHASE_KEY_RE.pattern)
    return value


def _verify_state(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    phase = _phase(args)
    repo, mods = _mods(config, "agentic_verify")
    av = mods.agentic_verify
    try:
        state = av.load_state(repo, phase)
    except av.VerifyError:
        raise _bridge._unavailable("verification state unreadable") from None
    if state is None:
        raise SubcommandError(404, "verify_state_not_found", "no verification state for phase")
    code, payload = av.get_status(repo, phase)
    if code != av.EXIT_OK:
        detail = payload.get("findings") or [payload.get("error") or "status error"]
        raise _bridge._unavailable(str(detail[0])[:200])
    return _plain_object(payload)


def _hitl_queue(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    scope = _bridge._opt_str(args, "scope", _SCOPE_MAX)
    status = _bridge._opt_str(args, "status", 16) or "open"
    repo, mods = _mods(config, "hitl_queue")
    hq = mods.hitl_queue
    if scope is not None and hq.SCOPE_RE.fullmatch(scope) is None:
        raise _bridge._bad("scope must match %s" % hq.SCOPE_RE.pattern)
    try:
        code, payload = hq.list_questions(repo, scope=scope, status=status)
    except hq.HitlError as exc:
        raise _bridge._unavailable(str(exc)[:200]) from None
    if code != hq.EXIT_OK:
        raise _bridge._bad(str(payload.get("error") or "invalid request"))
    return _plain_object(payload)


def _issue_sync(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    _bridge._args(args)
    repo, mods = _mods(config, "issue_sync")
    isync = mods.issue_sync
    try:
        _code, payload = isync.status(repo)
    except isync.SyncError as exc:
        raise _bridge._unavailable(str(exc)[:200]) from None
    return _plain_object(payload)


def _pr_state(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    phase = _phase(args)
    repo, mods = _mods(config, "pr_merge")
    pm = mods.pr_merge
    try:
        state = pm.load_state(repo, phase)
    except pm.PRMergeError as exc:
        raise _bridge._unavailable(str(exc)[:200]) from None
    if state.get("pr_number") is None and state.get("branch") is None:
        raise SubcommandError(404, "pr_state_not_found", "no PR state for phase")
    return _plain_object(state)


def _superpowers(args: Dict[str, Any], config: Any) -> Dict[str, Any]:
    args = _bridge._args(args)
    tool = _bridge._opt_str(args, "tool", 41)
    repo, mods = _mods(config, "superpowers_overlay")
    sp = mods.superpowers_overlay
    try:
        overlay, warnings = sp.load(repo)
    except sp.OverlayError as exc:
        raise SubcommandError(503, "overlay_invalid", str(exc)) from None
    out = {"active": overlay is not None, "warnings": warnings, "flow": sp.flow(overlay), "findings": sp.check(repo)}
    if tool is not None:
        out["tool"] = tool
        out["skills"] = sp.skills_for(overlay, tool)
    return _plain_object(out)


def register() -> None:
    """Register the pool subcommands (idempotent)."""
    for name, handler in (
        ("pools", _pools),
        ("pool", _pool),
        ("workpool-plan", _workpool_plan),
        ("fabric", _fabric),
        ("fabric-brief", _fabric_brief),
        ("steer", _steer),
        ("steer-history", _steer_history),
        ("superpowers", _superpowers),
        ("verify-state", _verify_state),
        ("hitl-queue", _hitl_queue),
        ("issue-sync", _issue_sync),
        ("pr-state", _pr_state),
    ):
        _dispatch.register_subcommand(name, handler, auth=True, wants_config=True)
