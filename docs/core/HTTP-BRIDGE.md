# Core HTTP bridge (v10 phase 42)

Core's Tornado app (`python3 -m core_app.server`) serves `POST /dispatch`. Until
phase 42 its registry only knew `help` and `version`. The bridge registers the
real dispatch chain (the `omp-plugin/scripts` tools, run records and event log)
as **read-only** subcommands so skills, the Omp UI and other clients reach one
framework instead of shelling out per call.

Tornado stays the pinned framework (`tornado>=6.6.2,<6.7` in `pyproject.toml`,
`tornado==6.6.2` in `requirements.txt`). No dependency was added.

## Configuration

| Variable | Meaning |
|----------|---------|
| `CORE_API_TOKEN` (also `CORE_AUTH_TOKEN`) | Bearer token. **Required**: every bridge subcommand fails closed with 401 when no token is configured. Alone it also authorises `/checkpoints/*`. |
| `CORE_CHECKPOINT_TOKEN` | When set, the only token accepted by `/checkpoints/*`, so the API token cannot roll trees back. It is also accepted for reads; alone it authorises everything. |
| `CORE_CHECKPOINT_ROOTS` | Directories (`:`-separated) under which project paths and `store_dir` must lie (strict descendants). Unset: the working directory, except that a server started in `$HOME` or a directory containing it (such as `/`) refuses every checkpoint request. `CORE_REPO_ROOT` does not affect it. |
| `CORE_CHECKPOINT_STORE` | Default `store_dir` (default: `.core-checkpoints` under the working directory). |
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
| `stacks` | none | Workflow stack resources: `ok`, `count`, `stacks` (`id`, `title`, `when`, `steps`, `breaker`), `errors`. Empty `errors` means every stack validated. |
| `stack-plan` | `stack` (1..64) | Resolved plan for one stack: ordered `steps` (tool, role, workflow, state_dir, workbooks, artefacts, ww_task), `breaker`, `resources`. 404 `stack_not_found` when unknown. |
| `stack-breaker` | `stack` (1..64), `now?` (UTC `YYYY-MM-DDTHH:MM:SSZ`) | Stored breaker state for the stack; with `now`, the read-only admission check (`allowed`, `probe`, `state`, `retry_at`, `consecutive_failures`). 400 on a bad `now`, 503 when the stack set or state file is invalid. |
| `stack-breakers` | `now?` (UTC `YYYY-MM-DDTHH:MM:SSZ`) | One read-only call returning `count` and `stacks` — the same row as `stack-breaker` for every stack, sorted by id (phase 59; replaces N+1 UI reads). 400 on a bad `now`, 503 when any stack or state file is invalid. |
| `pools` | `limit?` (1..200) | Persisted pool plans (`.gsd/_pool/*/plan.json`), newest first: `pool_id`, `goal`, `pool_size`, `units`, `bound`, `parked`, `waves`; `invalid` counts unreadable plans (phase 65). |
| `pool` | `pool_id` (`pool-<12 hex>`) | One persisted plan: per unit the subcommand, workbooks, wave, worker, Swarm agent hint and affinity, plus `shared_workbooks`. 404 `pool_not_found`; symlinked or mismatched plan files are refused. |
| `workpool-plan` | `assignment` (object, <=64 KiB, <=100 units), `pool_size?` (1..32) | Pure `workpool_plan.py` plan (`exit_code` 0 all bound, 1 some parked). Nothing is persisted. |
| `fabric` | `scope`, `kind?`, `tool?`, `workbook?`, `unit?`, `since?`, `limit?` (1..1000) | Memory-fabric entries for a scope, ordered by seq, with `total` and `invalid_lines`. |
| `fabric-brief` | `scopes` (1..5), `tool?`, `workbooks?` (<=10), `unit?`, `limit?` (1..50) | The ranked brief a kickoff would embed: `entries` and `markdown`. |
| `steer` | `scope`, `plan` XOR `pool_id`, `results?`, `breaker?`, `overrides?`, `policy?` (each <=64 KiB) | Pure `session_steer.steer` decision: per-unit action, reason codes, ranked alternatives, session verdict. Pins are validated against the registry. Never records (recording is `session_steer.py --record`). |
| `superpowers` | `tool?` | Read-only Superpowers overlay view: `active`, `warnings`, the step `flow`, drift `findings` from `superpowers_overlay.py check`, and with `tool` the worker `skills` its briefs carry. A malformed overlay is 503 `overlay_invalid`. |
| `steer-history` | `scope`, `unit?`, `limit?` (1..1000) | Decisions previously recorded into the fabric for the scope. |
| `verify-state` | `phase` (1..61, `^[a-z0-9][a-z0-9._-]{0,60}$`) | Read-only Agentic Verification summary for the phase: `phase_status`, `digest`, `claims`, `claims_passed`, `fatal_claims`, `evidence`, `hitl`, `budget` (v19). 404 `verify_state_not_found`; 503 on unreadable/malformed state. |
| `hitl-queue` | `scope?` (`^[a-z]+:[A-Za-z0-9][A-Za-z0-9._-]{0,80}$`), `status?` (`open`/`answered`/`all`, default `open`) | Read-only HITL queue listing: `count` and `questions` (`key`, `scope`, `statement`, `options`, `recommended`, `answered`, `answer`). Missing queue is an empty list. 400 on bad `status`/`scope`; 503 on a corrupt `queue.jsonl`. |
| `issue-sync` | none | Read-only Linear -> Notion sync summary: `status` (`ok`/`degraded`), `milestone` (ids + correlation token), `phases`, `pending`, `divergences`. Missing state is an empty `ok` view (v19). |
| `pr-state` | `phase` (same shape as `verify-state`) | Read-only PR state sidecar (`.gsd/_pr/<phase>.json`): `branch`, `pr_number`, `pr_url`, `head_sha`, `merged`, `merge_commit`. 404 `pr_state_not_found`; 503 on unreadable/malformed state (v19). |

## Errors

| Status | `error` | When |
|--------|---------|------|
| 400 | `invalid_request` | Bad or out-of-range args, malformed run id, invalid assignment (detail names the problem). |
| 401 | `unauthorized` | Missing, wrong or non-Bearer credentials, or no token configured. |
| 404 | `unknown_subcommand` / `run_not_found` / `stack_not_found` | Unregistered name; no readable log for the run id; no such workflow stack. |
| 503 | `bridge_unavailable` | `omp-plugin/scripts` missing under the repo root, or a script a subcommand needs failed to load (detail names that script; other subcommands keep working). |
| 500 | `handler_error` | A handler raised unexpectedly. The body carries only `request_id`; the message is in the server log. |
| 503 | `shutting_down` | Dispatch or checkpoint request received, or still queued, after `SIGTERM`/`SIGINT`. A running capture or rollback finishes and replies first; one still running after ten minutes is abandoned and the server exits with status 1. |

## Operational endpoints (v15 phase 65)

| Endpoint | Auth | Behaviour |
|----------|------|-----------|
| `GET /health` | none | Liveness: the process answers. |
| `GET /ready` | none | Readiness: `repo_root` is a directory, `omp-plugin/registry/tools.json` parses to a non-empty tool list, and every bridge script exists. 200 `{"status": "ready", "checks": {...}, "auth_configured": bool}` or 503 `not_ready`. Booleans only; no paths. |
| `GET /metrics` | bearer | Prometheus text: `core_http_requests_total{route,method,status}`, `core_http_request_duration_seconds_{sum,count}{route}` and `core_uptime_seconds`. Labels are the handler class, method and status, never a path or query. |

Every response carries `X-Request-Id`: a client-supplied id is echoed only when
it matches `[A-Za-z0-9._-]{1,64}`, otherwise a fresh 16-hex id is minted. Errors
raised by Tornado itself (unmatched route, wrong method, unhandled exception)
are JSON `{"error": "not_found"|"method_not_allowed"|"internal_error"|..., "request_id"}`
with the same security headers; an unhandled exception never leaks its message.
The `core.access` logger writes one JSON line per request
(`method`, `path` without the query string, `status`, `ms`, `route`,
`request_id`, `remote_ip`) at INFO, WARNING for 4xx and ERROR for 5xx. The UI lists
persisted workpools next to the stacks panel (`pools`, then `pool` for the
wave/worker/workbook matrix), with the same stale-response guards.

## Safety properties (each is a test)

- Read-only: no run is created and nothing under `.gsd` is written by any bridge subcommand (including `stacks`, `stack-plan` and `stack-breaker`: the breaker state is never written through the bridge).
- Run ids are validated by `dispatch_events`; `../x`, absolute paths, NUL bytes and symlinked logs never leave `.gsd/_events`.
- Libraries load in process by file path, per subcommand (no subprocess, no shell, no caller-supplied path); each successful load is cached per (repo root, script), a failure is not cached, and a missing or broken script returns 503 naming it only for the subcommands that need it.
- Event data was redacted at emission (phase 39); the bridge adds no new data source.

## Live UI (v10 phase 43)

`GET /ui` serves a small, framework-free page from the same Tornado app, so an
operator can watch which subcommand and workbook each fan-out unit was bound to
(run → unit → subcommand → workbook) and its state, live.

1. Run `CORE_API_TOKEN=... CORE_REPO_ROOT=/path/to/checkout python3 -m core_app.server`.
2. Open `http://127.0.0.1:8080/ui`, paste the token, press **Connect**.
3. Pick a run. A running run refreshes every 2 seconds and stops when it finishes.

The shell and its two assets (`/ui/app.js`, `/ui/app.css`) are public and contain
no run data; all data comes from the authenticated `runs` / `run-tree` subcommands above.

| State shown | When |
|-------------|------|
| Not connected | Page just loaded, no token entered yet. |
| Access denied | 401: token missing or rejected. |
| Bridge unavailable | 503: `omp-plugin/scripts` missing under `CORE_REPO_ROOT`. |
| Cannot reach the server | Network failure; the old tree is cleared, never shown as current. |
| No runs / empty run | Nothing has been emitted yet (the page says how runs are produced). |
| Running / complete / partial / error | The run's reduced event state. |

Status is always text plus a glyph (`✓ succeeded`, `✗ failed`, `… running`,
`○ pending`, `⏸ parked`), never colour alone. Keyboard: Up/Down move, Right
expands or enters, Left collapses or goes to the parent, Home/End jump,
Enter/Space toggle; the focused unit's error code and summary appear below the
tree. Filters: status and a text search. `prefers-reduced-motion` is respected
(there is no animation).

Security properties (each is a test or was checked in a real browser):
the token lives only in a JavaScript closure (not the URL, DOM, storage or
console) and the input is cleared on connect; a strict CSP
(`script-src 'self'; style-src 'self'; default-src 'none'; frame-ancestors 'none'`)
forbids inline script and style; every run-supplied string reaches the page
through `textContent` only, so an `<img onerror>` in an error summary renders as
literal text. After a reload you must connect again (nothing is persisted).
Tests: `tests/test_core_ui.py` (routes, headers, served structure) and
`tests/test_core_ui_js.py` (the real `app.js` under `node`).

Tests: `tests/test_core_bridge.py`, `tests/test_core_bridge_runs.py`,
`tests/test_core_bridge_fanout.py`; contract in
`.planning/phases/42-core-bridge/PLAN.md`.

## Multi-workbook units (v10 phases 44–45)

A fan-out unit may bind a subcommand that declares K workbooks. `run-tree` then
returns K workbook nodes `unit:<id>/workbook/<i>` (1-based, in workbook order)
under the unit's subcommand node; a single-workbook unit keeps
`unit:<id>/workbook`. Reduced units in `model` carry `workbooks` (always a list)
next to `workbook` (set only for one workbook). `trace` units carry the same
`workbooks` list and check one verbatim brief per workbook. Join events for
K > 1 units carry `workbooks` and, after verification, `steps`
(`[{"workbook": path, "ok": bool}]` in workbook order); events without steps
keep the exact 14-key envelope, and K == 1 output is unchanged. Run-tree
workbook nodes show `succeeded`/`failed` from aligned steps, else the unit's
status. `trace` adds the `steps_consistent` invariant: recorded steps must
align with the manifest workbooks one-for-one, never appear on a
single-workbook unit, and a `succeeded` unit must have no failed step.

## Live push (v13 phase 55, hardened in v14 phase 58)

`POST /stream/ticket` (bearer-authenticated, same token as `/dispatch`)
mints a one-time opaque ticket and sets it in an
`HttpOnly; SameSite=Strict; Path=/stream` cookie (add `Secure` with
`CORE_COOKIE_SECURE=true` behind TLS); the JSON body is `{"ttl_s": 30.0}`
and never contains the raw ticket. Tickets are stored SHA-256-hashed,
single-use, expire after the TTL, and the store is capped at 64 (oldest
evicted first).

`GET /stream` reads that cookie (no query parameter is accepted — a
`?ticket=...` URL returns 401), clears it, consumes the ticket once and holds
a Server-Sent Events stream (`Content-Type: text/event-stream; charset=utf-8`,
`Cache-Control: no-store`, `X-Accel-Buffering: no`):
- first frame: `event: ready` with `data: {"retry_ms": 2000}`;
- when `<CORE_REPO_ROOT>/.gsd` changes (Linux inotify recursive watcher with a
  500 ms debounce, or a bounded polling scan when inotify is unavailable): `event: change` with a JSON `{"at": ...}` payload;
- idle: `": keepalive"` comment frames.

Missing, unknown, expired or reused cookie tickets return 401
`{"error": "invalid_ticket"}`. The bearer token never travels in a URL. The
watcher is `StreamHub.start()` (called by `core_app.server.main`); it exposes
`watcher_kind` (`"inotify"` or `"poll"`). Graceful shutdown stops the watcher
and wakes all subscribers so SSE connections close promptly.

The UI (`/ui`) POSTs `/stream/ticket` with `credentials: "same-origin"`
after Connect, opens `new EventSource("/stream")` (same-origin cookies are
attached automatically) and refreshes on `change` without the 2 s poll. If the
stream errors, it refreshes and reconnects with a fresh ticket, backing off from
1 s and doubling up to 30 s, and refreshes again once reconnected. While there is
no stream (including when `EventSource` is unavailable) it falls back to the 2 s
poll while live.

## Workflow stacks panel (v13 phase 56, v14 phase 59)

After Connect the UI fetches `stacks` and `stack-breakers` in parallel
(bridge) and renders each stack row as `<title> (<id>)  step -> step ...
breaker state` (text only; token stays in the closure). Selecting a stack row
fetches `stack-plan` and shows the ordered steps with role, workflow and
workbooks, plus resources and breaker settings in the detail box. SSE
`change` frames refresh both the run tree and the stacks list.

## HTTP hardening (v14 phase 59)

Every Core handler inherits `CoreHandler` (`core_app/web.py`) and sends
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(), microphone=(),
geolocation=()` and `Cross-Origin-Opener-Policy: same-origin`; JSON responses
send `Cache-Control: no-store`. JSON request bodies larger than
`CORE_MAX_BODY_BYTES` (default `1048576`) are rejected with
`413 {"error": "request_too_large"}` before parsing on `/dispatch`,
`/checkpoints/*` and `/stream/ticket`. The transport refuses bodies over four
times that cap with a bare 400 before buffering them, allows 30 s to send a
body and closes idle connections after 60 s.
