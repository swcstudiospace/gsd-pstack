# Phase 48 PLAN

## workflow_stack.py additions
- `load_breaker(path, stack_id)`, `save_breaker(path, state)` (confined, atomic), `check_breaker(spec, state, now)`, `apply_results(spec, state, stack, results, now)`, `validate_results(stack, results)`.
- CLI: `check`, `record`, `state`; `--state-dir` default `<repo>/.gsd/workflow-stacks`; exit codes 0 ok, 1 invalid, 2 usage, 3 breaker open.
- Results JSON: `{"stack"?: id, "steps": [{"index": 1-based, "tool": tool, "ok": bool, "evidence"?: str}]}`; either complete all-ok or a prefix ending in `ok: false`; anything else exits 1 with no state change.

## Bridge
- `_SCRIPT_NAMES` gains `workflow_stack`; handlers `stacks` (list), `stack-plan` (`stack` arg), `stack-breaker` (`stack` arg, optional `now` for read-only check — no write; without now report stored state).

## Lanes
- W: `omp-plugin/scripts/workflow_stack.py`
- T1: `tests/test_workflow_stack_breaker.py`
- B: `core_app/bridge.py`, `tests/test_core_bridge_stacks.py`
- D: `docs/core/WORKFLOW-STACKS.md` (breaker section), `docs/core/HTTP-BRIDGE.md`

## Success criteria
1. Transitions pinned: closed -> open at threshold, fail-fast while open with no write, half_open probe at cooldown, probe success closes (closes+1), probe failure reopens (trips+1), pass resets consecutive failures.
2. Wrong stack / malformed state / malformed results / traversal state dir refused with no mutation; state file atomic and confined.
3. Bridge subcommands return stack list/plan/breaker over Tornado with auth; unknown stack 404/400; no writes.
4. Full suite, gates, self-tests green; live server check.
