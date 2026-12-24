# Decision record: Tornado as Core's application framework

Status: **adopted** (owner decision at v5 commissioning, STATE decision 2; built out in v10 phases 42–45).
Question tracked as Linear SPE-50875: adopt Tornado versus keep the current approach.

## Decision

Core's HTTP application is built on Tornado, as a pinned dependency:

- `pyproject.toml` is canonical: `tornado>=6.6.2,<6.7`.
- `requirements.txt` carries the exact pin `tornado==6.6.2` and must be kept in sync; CI installs it.
- No other runtime dependency was added by v10.

## What exists today

| Surface | Where | Notes |
|---|---|---|
| Health and version | `core_app/app.py` | public, as before |
| Checkpoint routes | `core_app/checkpoint.py`, `core_app/app.py` | bearer-gated (v5) |
| `/dispatch` registry | `core_app/dispatch.py`, `core_app/app.py` | `help`, `version`, plus the bridge subcommands |
| Dispatch bridge | `core_app/bridge.py` | seven read-only, bearer-gated subcommands over the real dispatch chain (v10 phase 42) |
| Omp live UI | `core_app/ui.py`, `core_app/static/` | `GET /ui`, polling, strict CSP (v10 phase 43) |

Contract and errors: `docs/core/HTTP-BRIDGE.md`.

## "Keep the current approach" versus Tornado

The current approach was to shell out to the `omp-plugin/scripts` CLIs once per call. Those scripts are standard-library only and remain fully usable on their own: **Tornado is not on the path of the dispatch chain itself**, so rolling it back removes the HTTP surface and nothing else.

What the Tornado app adds over per-call shelling out, all observed in the tests:

- One auth and error policy for every client (bearer token, fail closed with 401 when none is configured; 400/404/503 without tracebacks).
- In-process loading of the scripts by file path, once per repo root: no subprocess, no shell, no caller-supplied path reaches a command line.
- One place to serve the Omp UI next to the data it renders.

Not measured: no latency or throughput comparison was run, so none is claimed. Alternatives to Tornado were not benchmarked; the framework choice was the owner's at v5.

## Consequences and limits

- The bridge loads its scripts together: one failing import makes every bridge subcommand return 503.
- The UI polls every 2 seconds. Tornado supports WebSockets but none are built.
- Auth is a single shared bearer token. The server binds `127.0.0.1` by default; there is no TLS termination in Core.
- The bridge is read-only. Write-capable subcommands would need an authorization model first.

## Upgrading or removing

- Bump: change `pyproject.toml` and `requirements.txt` together, then run the full suite (`python -m unittest discover -s tests` in an environment with the pinned Tornado).
- Remove: delete `core_app/` routes and the two pin lines; the dispatch scripts and their tests do not import Tornado.

## Revisit when

- Core must be reachable by more than one trusted local user (TLS, per-user auth).
- Operators need push updates rather than polling.
- A subcommand must change state rather than read it.

## Core files rounded out (v15 phase 65)

`core_app/web.py` (request id, JSON errors, `NotFoundHandler`, `log_request`),
`core_app/metrics.py` (bounded in-process counters), `core_app/ops.py`
(`/ready`, bearer-gated `/metrics`) and `core_app/bridge_pool.py` (pool, fabric
and steering subcommands) complete the framework surface the Tornado decision
adopted. Still deferred on purpose: Tornado is the HTTP edge only, so no ORM,
templates or websocket layer; scripts stay stdlib and Tornado-free (rollback
remains deleting `core_app/`).
