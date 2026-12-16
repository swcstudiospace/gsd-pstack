# Phase 42 PLAN

## Contract

### core_app/dispatch.py (lane C)
- `class SubcommandError(Exception)`: `__init__(self, status: int, code: str, detail: str = "")`; attrs `.status .code .detail`.
- `register_subcommand(name, handler, *, auth=False, wants_config=False)`; metadata kept per name.
  `wants_config=True` => called as `handler(args, config)`; else `handler(args)` (unchanged).
- `get_meta(name) -> {"auth": bool, "wants_config": bool}` (default both False for unknown/legacy).
- `help`/`version` stay `auth=False`. Existing behaviour byte-identical for them.

### core_app/app.py (lane C)
`DispatchHandler.post`: after the handler lookup, if `meta.auth` -> `_require_authorized(self)` (401 `{"error":"unauthorized"}`);
call `handler(args, config)` when `meta.wants_config`. `SubcommandError` -> `status` + `{"error": code, "detail": detail}`
(detail omitted when empty). Other exceptions keep the existing 500 `handler_error` path.
`make_app` calls `bridge.register()` once (idempotent) before building the Application.

### core_app/config.py (lane A)
`Config.repo_root: Optional[Path] = None`; `from_env` reads `CORE_REPO_ROOT` (blank => None). Property/helper `resolved_repo_root()` => `repo_root or Path.cwd()`.

### core_app/bridge.py (lane A)
`register()` registers, each `auth=True, wants_config=True`, READ-ONLY:
| subcommand | args | result |
|---|---|---|
| `tools` | `kind?` str in {gsd,swarm,task} | `{"count": n, "tools": [{"name","suite_entry","kind","coverage","workflow","playbooks": int}]}` sorted by name |
| `route` | `prompt` str 1..8000, `tool?` str, `strict_first_token?` bool | `{"selection": <runner.select_tool result, JSON-safe>, "warnings": [...]}`; creates NO run, writes NOTHING |
| `runs` | `limit?` int 1..200 (default 50) | `{"runs": [{"run_id"}], "latest": id or null}` newest first |
| `run-tree` | `run_id?` (default latest) | `{"run_id", "state", "model": <dispatch_events model>, "tree": <runtree render_json parsed>}` |
| `events` | `run_id` required, `since?` int>=0 (default 0), `limit?` 1..500 (default 200) | `{"run_id","events":[events with seq>since, seq order],"next_since":int,"truncated":bool,"invalid_lines":int}` |
| `trace` | `limit?` int 1..200 | `dispatch_trace.collect(repo, None, limit)` as JSON dict (NEVER accept a manifests path from the caller) |
Errors via `SubcommandError`: bad args -> 400 `invalid_request`+detail; unknown/missing run -> 404 `run_not_found`;
strict near-miss rejection in `route` -> 400 `invalid_request`+runner message; `omp-plugin/scripts` absent or an
import failure -> 503 `bridge_unavailable`. Scripts are imported by prepending `<repo_root>/omp-plugin/scripts` to `sys.path`
inside bridge (never executed as subprocesses, no shell, no user path joins; run ids validated by the library).
Module loading is lazy and cached per repo root.

### omp-plugin/scripts/dispatch_events.py (lane D)
Add public `list_runs(repo, limit=50) -> list[str]`: valid `*.jsonl` regular files (no symlinks), newest first by (mtime desc, name desc).
`latest_run_id` becomes `list_runs(repo, 1)[0]` or None (delete the duplicated scan). Behaviour of `latest_run_id` unchanged.

## Lanes (file-disjoint)
- A: `core_app/bridge.py`, `core_app/config.py`
- B: `tests/test_core_bridge.py` (new) — end-to-end over Tornado `AsyncHTTPTestCase`
- C: `core_app/dispatch.py`, `core_app/app.py`
- D: `omp-plugin/scripts/dispatch_events.py`, `tests/test_dispatch_events.py` (additions)

## Success criteria
1. Without the token every bridge subcommand returns 401; `help`/`version` stay public and unchanged.
2. With the token: `tools` lists all 78; `route` matches `runner.dispatch --dry-run` selection and writes nothing; `runs`/`run-tree`/`events` reflect a real event log built with `dispatch_events.emit`; `trace` returns the phase 38 trace.
3. Hostile `run_id` (`../x`, absolute, NUL, symlinked log) never leaves `.gsd/_events`; oversized prompt/limit rejected 400.
4. Missing `omp-plugin/scripts` => 503; no traceback in any response.
5. `python -m unittest tests.test_core_bridge tests.test_core_app tests.test_checkpoint_http tests.test_dispatch_events` green under tornado==6.4.1; `catalog_lint`, quality gates green; Muse 5/5 + green `foundation`.

## Addendum A — `fanout-plan` (gap found against "validate mappings before execution")
`fanout-plan` (auth=True, wants_config=True, READ-ONLY): validates a fan-out assignment and returns the binding plan
without running or recording anything (`fanout_dispatch.plan` is pure; `would_persist` is false).
- args: `assignment` required JSON object (<=64 KiB serialised, <=100 units) as in `fanout_dispatch.validate_assignment`
  (`goal`, `units[{id,task,tool?,verify?}]`). `verify` is NEVER executed.
- result: `{"exit_code": 0|1, "plan": <fanout_dispatch.plan payload>}` (exit 1 = some unit parked; HTTP 200 either way).
- errors: not an object / oversize / `FanoutError` -> 400 `invalid_request` + detail (the FanoutError message).
- `fanout_dispatch` is added to the lazily loaded script set (same by-path loader).
- Lanes: E1 `core_app/bridge.py`; E2 `tests/test_core_bridge_fanout.py` (new).
