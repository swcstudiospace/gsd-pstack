<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"d4406dd0a08ee0f7b45c59f7304ffb7cbafdfbb379e6e36998212a749cbeb0e1","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["core_app/ledger.py","core_app/metrics.py","core_app/ops.py","core_app/server.py","core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides Core's HTTP server lifecycle, shared handler behaviour, readiness and metrics endpoints, static UI serving, live event streaming, browser UI logic, and Solana checkpoint anchoring.

## Interface

- `core_app/ledger.py` exports `SolanaAnchor`; its `anchor(digest, checkpoint_id)` returns a dict with `network`, `signature`, `slot`, and `status`. The visible body does not reference `checkpoint_id`.
- `core_app/metrics.py` exports `Metrics` with `observe(route, method, status, seconds)`, `snapshot()`, and `render()`.
- `core_app/ops.py` exports `ReadyHandler`, `MetricsHandler`, `readiness(config)`, and `BRIDGE_SCRIPTS`. `readiness` returns `ready`, `checks`, and `auth_configured`.
- `core_app/server.py` exports `main(argv=None)` and `shutdown(app, server, timeout_s)`; `main` applies `--host`/`--port` over `Config.from_env()`.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, and constants including `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, and `WATCH_DEBOUNCE_S`. `StreamHub` provides ticket minting/consumption, subscriptions, `signature()`, and `scan()`.
- `core_app/ui.py` exports `ui_routes()`, returning routes for `/ui/?` and `/ui/(app\.js|app\.css)`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request(handler)`.
- `core_app/static/app.js` has no imports; under Node it exports the listed pure/DOM helpers including `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `coalesce`, `render`, `renderStacks`, and `renderPools`, and it calls `init()` when `document.getElementById` exists.

## Contracts

- In `core_app/ledger.py`, `anchor` wraps its body in `try/except` and returns `_result("unavailable")` on unexpected exceptions; no configured keypair path from `SOLANA_PRIVATE_KEY_PATH` or `CORE_SOLANA_KEYPAIR` returns `simulated` with null signature and slot. `live` is returned only after a pubkey, a parsed transfer signature, and an observed slot are all obtained; the memo is `digest[:32]`, empty or whitespace-only memo/digest yields `unavailable`, and `_run_cli` returns `None` on exception, timeout, or non-zero exit.
- In `core_app/metrics.py`, routes not matching `[A-Za-z0-9_]{1,64}` become `other`, methods outside the fixed set become `OTHER`, negative durations are clamped with `max(0.0, seconds)`, and all mutations and snapshots hold the same lock.
- In `core_app/ops.py`, readiness requires the repo root directory, all `BRIDGE_SCRIPTS` files under `omp-plugin/scripts`, and a non-empty list at `tools` in `omp-plugin/registry/tools.json`; registry read/parse failures set that check to `False`. `ReadyHandler` also returns 503 when `lifecycle.draining` is truthy. `MetricsHandler` returns early unless `_app._require_authorized(self)` succeeds, and writes an empty body when the `metrics` setting is `None`.
- In `core_app/server.py`, `shutdown` stops the server, stops and closes the stream hub when present, drains the lifecycle, waits up to 600 seconds for pending checkpoints, then waits for connections until the deadline plus a one-second flush grace when checkpoints completed; it returns `False` if checkpoints remained pending.
- In `core_app/static/app.js`, `describeView` maps error statuses 401, 503, and 404 to `unauthorized`, `unavailable`, and `empty`, non-positive or non-numeric statuses to `unreachable`, and unknown model states to `error`. Rendering builds row text through `textContent` and `createTextNode`.
- In `core_app/stream.py`, tickets are stored by SHA-256 hash, pruned by expiry, capped by evicting the earliest-expiring entry, and consumed by removal; tokens longer than 256 characters are rejected. `signature()` caps scanning at `MAX_SCAN_ENTRIES` and records that cap in its returned tuple. `broadcast` drops the oldest queued frame once when a subscriber queue is full before retrying.
- In `core_app/ui.py`, only the fixed index and asset entries are served; an unknown asset name raises 404 and a missing whitelisted file returns 503 with `ui_asset_missing`.
- In `core_app/web.py`, `CoreHandler.request_id` echoes an incoming header only when it fully matches `[A-Za-z0-9._-]{1,64}`, otherwise it uses 16 hex characters from `uuid4`; `write_error` emits JSON with a mapped error code and the request id.

## Connections

- `core_app/ops.py`, `core_app/stream.py`, and `core_app/ui.py` depend on `CoreHandler` from `core_app/web.py`; `core_app/ops.py` and `core_app/server.py` depend on `Config` from `core_app/config.py`.
- `core_app/ops.py` handlers defer importing `core_app/app.py` to call `_config_for`, `_write_json`, `_require_authorized`, and `_accepted_tokens`. `core_app/server.py` imports `Lifecycle`, `_allowed_roots`, and `make_app` from `core_app/app.py`.
- Handlers and server code read Tornado application settings keys `metrics`, `stream_hub`, and `lifecycle`.
- `core_app/ledger.py` depends only on the standard library, environment variables, files, and the external `solana` executable found by `shutil.which`, invoked through `subprocess.run` with a 30-second timeout.
- `core_app/static/app.js` calls `POST /dispatch` with subcommands such as `runs`, `run-tree`, `stacks`, `stack-breakers`, `stack-plan`, `pools`, and `pool`, plus `POST /stream/ticket` and `EventSource("/stream")`.

## Review notes

- Check changes to `digest[:32]`, signature/slot extraction regexes and recursive field searches, environment-variable precedence, and subprocess argv construction in `core_app/ledger.py`; the RPC URL is placed in a temporary JSON config file rather than argv.
- Check label cardinality and locking when changing `core_app/metrics.py`, especially route sanitisation, method mapping, and sorted rendering.
- Check that readiness failures remain boolean-only, draining still forces 503, and authorization still precedes metrics output in `core_app/ops.py`.
- Check signal handling, checkpoint waiting, abandoned-shutdown exit behaviour, and body-size/timeout settings when changing `core_app/server.py`.
- Check ticket single-use consumption, cookie clearing, queue-full handling, inotify fallback, debounce, and unsubscribe paths when changing `core_app/stream.py`.
- Check the fixed asset whitelist, cache behaviour, and header sets when changing `core_app/ui.py` or `core_app/web.py`.
- Check generation/discard logic, 401 sign-out, stream-versus-poll switching, and DOM text insertion when changing `core_app/static/app.js`.

<!-- openwiki:generated -->

## Files

- `core_app/ledger.py`
- `core_app/metrics.py`
- `core_app/ops.py`
- `core_app/server.py`
- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
