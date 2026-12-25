<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"bd4606ab46ccfb6a447ab2d2de64fefead05fe2e5d83224a4a8a65a8a999ca2b","sourceSha":"5997a4947caa2c6dd9242024398b5469d2849583","sources":["core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the browser interface for dispatch runs, workflow stacks, and workpools, its live-update transport, static-asset serving, and shared HTTP handler behaviour.

## Interface

- `core_app/static/app.js` exports, when `module.exports` exists, `STATUS_LABELS`, `statusLabel`, `defaultExpanded`, `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `pollDelay`, `nextDelay`, `reconnectDelay`, `coalesce`, `render`, `detailText`, `breakerLabel`, `renderStacks`, `stackDetail`, `mergeStackRows`, `stackFailureMessage`, `stacksStatusLine`, `poolRows`, `renderPools`, `poolDetail`, and `poolsStatusLine`; `init()` runs automatically when `document.getElementById` exists and binds the connect form, run selector, filters, refresh button, and tree keyboard handling.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, and the constants `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, `TICKET_COOKIE_PATH`, `WATCH_DEBOUNCE_S`, and `WATCH_RETRY_MAX_S`; `StreamHandler.get()` implements the SSE endpoint and `StreamHub` provides `mint_ticket`, `consume_ticket`, `subscribe`, `unsubscribe`, `broadcast`, `scan`, `start`, and `stop`.
- `core_app/ui.py` exports only `ui_routes`, which returns Tornado route tuples for the index and for `app.js`/`app.css` assets, handled by `UiIndexHandler` and `UiAssetHandler`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request`; `StreamHandler`, `UiIndexHandler`, and `UiAssetHandler` inherit from `CoreHandler`.

## Contracts

- In `core_app/static/app.js`, `flattenTree` prunes to matching nodes or their ancestors when a status/text filter is active and otherwise does not traverse collapsed subtrees; `nextFocus` clamps indices into range; `describeView` maps HTTP 401, 503, and 404 and non-positive/non-numeric statuses to distinct states, and any unrecognised model state to `error`; `apiCall` returns `{ok, status, body}` with `status: 0` and `body: null` on fetch failure and `body: null` on unparseable JSON; `reconnectDelay` caps exponential backoff at 30,000 ms; `pollDelay` returns a delay only for the `live` state.
- In `core_app/stream.py`, tickets are stored as SHA-256 hashes, expire after `ticket_ttl_s`, are evicted oldest-first beyond `max_tickets`, and are removed by `consume_ticket`, which also rejects non-strings, empty strings, and strings over 256 characters; subscriber queues are capped at 32 frames and `broadcast` drops the oldest frame when full; `signature` caps scanning at `MAX_SCAN_ENTRIES` entries; `StreamHandler.get()` clears the ticket cookie first and returns 401 `invalid_ticket` when the hub is missing or consumption fails.
- In `core_app/ui.py`, `_serve` returns 503 `ui_asset_missing` when a whitelisted file cannot be read, and `UiAssetHandler.get()` raises 404 for names outside `_ASSETS`.
- In `core_app/web.py`, `request_id` echoes an incoming header only when it fully matches `[A-Za-z0-9._-]{1,64}` and otherwise mints a 16-hex-character UUID fragment; `write_error` always finishes with a JSON body containing `error` and `request_id`; `NotFoundHandler.prepare` raises 404 for every unmatched route.

## Connections

- `core_app/static/app.js` depends on DOM element ids (`connect`, `token`, `run`, `status-filter`, `search`, `refresh`, `status`, `summary`, `tree`, `detail`, `stack-list`, `stacks-status`, `pool-list`, `pools-status`), `window.fetch`, and `EventSource`, calling `POST /dispatch`, `POST /stream/ticket`, and `GET /stream`.
- `core_app/stream.py` depends on Tornado's `IOLoop`/`PeriodicCallback`, `asyncio` queues, ctypes inotify, and the `<​repo>/.gsd` directory tree; `core_app/ui.py` reads files under `core_app/static` once and caches bytes in `_cache`; `core_app/web.py` depends on Tornado and optionally on a `metrics` object in application settings.

## Review notes

- Check that additions to `core_app/static/app.js` are added to the `module.exports` list and that `latest()` generation guards and the shared `planGen` detail-panel arbitration in `loadPoolPlan`/`loadStackPlan` still drop stale replies after token changes.
- Check that new statuses are added to `STATUS_LABELS` in `core_app/static/app.js`, since `showSummary` iterates its keys and `render` falls back to an `unknown` class otherwise.
- Check that changes to `core_app/stream.py` preserve single-use ticket consumption, the `_QUEUE_MAXSIZE` drop-oldest behaviour, the debounce window in `_on_watch_change`, and the inotify-to-polling fallback in `_flush_watch_change`/`_fallback_to_poll`.
- Check that `core_app/ui.py` gains no route that lets request data reach a filesystem path, that `_SECURITY_HEADERS` stays applied on both success and 503 paths, and that `core_app/web.py` `log_request` continues to log only `request.path`.

<!-- openwiki:generated -->

## Files

- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
