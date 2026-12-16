# Core HTTP bridge (v10 phase 42)

Core's Tornado app (`python3 -m core_app.server`) serves `POST /dispatch`. Until
phase 42 its registry only knew `help` and `version`. The bridge registers the
real dispatch chain (the `omp-plugin/scripts` tools, run records and event log)
as **read-only** subcommands so skills, the Omp UI and other clients reach one
framework instead of shelling out per call.

Tornado stays the pinned framework (`tornado>=6.4.1,<6.6` in `pyproject.toml`,
`tornado==6.4.1` in `requirements.txt`). No dependency was added.

## Configuration

| Variable | Meaning |
|----------|---------|
| `CORE_API_TOKEN` (also `CORE_CHECKPOINT_TOKEN`, `CORE_AUTH_TOKEN`) | Bearer token. **Required**: every bridge subcommand fails closed with 401 when none is configured. |
| `CORE_REPO_ROOT` | Repo that holds `omp-plugin/` and `.gsd/` (default: the working directory). `omp-plugin/` is not shipped in the `core_app*` wheel, so point this at a checkout. |
| `CORE_HOST`, `CORE_PORT` | Bind address (default `127.0.0.1:8080`). Keep it on loopback. |

`help` and `version` stay public, exactly as before.

## Subcommands

All are `POST /dispatch` with `{"subcommand": NAME, "args": {...}}` and an
`Authorization: Bearer <token>` header. Success is `{"subcommand", "result"}`;
errors are `{"error": code, "detail"?}` with no traceback.

| Subcommand | Args | Result |
|------------|------|--------|
| `tools` | `kind?` (`gsd`/`swarm`/`task`) | Registered tools: `name`, `suite_entry`, `kind`, `coverage`, `workflow`, `playbooks`. |
| `route` | `prompt` (1..8000), `tool?`, `strict_first_token?` | Which tool a prompt selects plus `warnings` (near-miss first tokens). Never creates a run. |
| `runs` | `limit?` (1..200) | Event-log run ids, newest first, and `latest`. |
| `run-tree` | `run_id?` (default latest) | Reduced event `model` and the run → unit → subcommand → workbook `tree`. |
| `events` | `run_id`, `since?`, `limit?` (1..500) | Events with `seq > since` in order, `next_since`, `truncated`, `invalid_lines`. Poll with `next_since`. |
| `trace` | `limit?` (1..200) | The dispatch trace (which subcommand and workbook each fan-out unit was bound to). Caller paths are never accepted. |
| `fanout-plan` | `assignment` (object, <=64 KiB, <=100 units) | Validates a fan-out assignment and returns the binding plan (`exit_code` 0 all bound, 1 some parked). Nothing is run or recorded and `verify` is never executed. |

## Errors

| Status | `error` | When |
|--------|---------|------|
| 400 | `invalid_request` | Bad or out-of-range args, malformed run id, invalid assignment (detail names the problem). |
| 401 | `unauthorized` | Missing, wrong or non-Bearer credentials, or no token configured. |
| 404 | `unknown_subcommand` / `run_not_found` | Unregistered name; no readable log for the run id. |
| 503 | `bridge_unavailable` | `omp-plugin/scripts` missing under the repo root or a script failed to load. |

## Safety properties (each is a test)

- Read-only: no run is created and nothing under `.gsd` is written by any bridge subcommand.
- Run ids are validated by `dispatch_events`; `../x`, absolute paths, NUL bytes and symlinked logs never leave `.gsd/_events`.
- Libraries load in process by file path (no subprocess, no shell, no caller-supplied path).
- Event data was redacted at emission (phase 39); the bridge adds no new data source.

Tests: `tests/test_core_bridge.py`, `tests/test_core_bridge_runs.py`,
`tests/test_core_bridge_fanout.py`; contract in
`.planning/phases/42-core-bridge/PLAN.md`.
