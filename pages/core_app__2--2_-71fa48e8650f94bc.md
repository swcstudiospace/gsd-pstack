<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"db84d11f0c381555238d30e41bf2ca9833c58052841866dba0bbbb01388f8fe0","sourceSha":"abaa577f2b1bb288f57cfc823bc185cfd4eeedd9","sources":["core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the browser dispatch run-tree UI, its static asset serving, the shared Tornado handler base, and the server-sent events channel that pushes change notifications to the browser.

## Interface

- `core_app/static/app.js` exports, when `module.exports` exists, `STATUS_LABELS`, `statusLabel`, `defaultExpanded`, `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `pollDelay`, `nextDelay`, `render`, `detailText`, `breakerLabel`, `renderStacks`, `stackDetail`, `mergeStackRows`, `stackFailureMessage`, `stacksStatusLine`, `poolRows`, `renderPools`, `poolDetail`, and `poolsStatusLine`; when `document.getElementById` exists it also runs the unexported `init()`, which wires the connect form, run selector, filters, refresh button, and tree keyboard handling.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, `TICKET_COOKIE_PATH`, `WATCH_DEBOUNCE_S`, and `WATCH_RETRY_MAX_S`; `StreamHub` provides `mint_ticket`, `consume_ticket`, `subscribe`, `unsubscribe`, `broadcast`, `change_frame`, `close_all`, `signature`, `scan`, `start`, `stop`, and `watcher_kind`, and `StreamHandler.get` serves `GET /stream`.
- `core_app/ui.py` exports only `ui_routes()`, which returns route tuples for `UiIndexHandler` at `/ui/?` and `UiAssetHandler` at `/ui/(app\.js|app\.css)`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request`; `StreamHandler`, `UiIndexHandler`, and `UiAssetHandler` all subclass `CoreHandler`, and `log_request` is shaped as a Tornado `log_function`.

## Contracts

- In `core_app/static/app.js`, `apiCall` POSTs JSON `{subcommand, args}` to `/dispatch` with an `Authorization` header built from the supplied token, and returns `{ok, status, body}` where a fetch exception yields `status: 0` and an unparseable body yields `body: null`; `describeView` maps error statuses 401, 503, and 404 to `unauthorized`, `unavailable`, and `empty`, a non-positive or non-numeric status to `unreachable`, and any other error status to `error`, while a model state is passed through only if it is one of `empty`, `live`, `complete`, `partial`, or `error`.
- In `core_app/static/app.js`, unknown statuses render as `? unknown` with CSS class `st-unknown`, `flattenTree` with an active filter keeps only nodes that match or have a matching descendant and forces kept nodes open, `pollDelay` returns 2000 only for state `live`, and `nextDelay` returns null while streaming; the `latest()` helper accepts a reply only when its sequence number is not below the highest already applied, and `discard()` invalidates every in-flight request.
- In `core_app/stream.py`, `mint_ticket` prunes expired tickets, evicts the oldest while at capacity, stores only the SHA-256 hex digest of the ticket with an expiry, and returns the plain ticket with `ttl_s`; `consume_ticket` rejects non-strings, empty strings, and strings longer than 256 characters, and pops the stored digest so a ticket validates at most once.
- In `core_app/stream.py`, `signature()` returns `None` when there is no repo root or `.gsd` is not a directory, otherwise a tuple of entry count, newest file mtime, total file size, a capped flag set once the count exceeds `MAX_SCAN_ENTRIES`, and a SHA-256 digest over relative paths, sizes, and mtimes; the first `_apply_signature` call only records the signature, and later calls broadcast `change_frame()` only when it changes.
- In `core_app/stream.py`, `broadcast` uses queues bounded at 32 entries and drops the oldest queued frame before retrying once when full; `StreamHandler.get` clears the ticket cookie before checking it, returns 401 JSON `{"error": "invalid_ticket"}` when the hub is missing or the ticket does not consume, writes an `event: ready` frame then forwards queued frames, emits `: keepalive` comments after `keepalive_s` idle seconds, breaks on a `None` frame, and always unsubscribes in `finally`.
- In `core_app/ui.py`, `_serve` only ever loads `index.html`, `app.js`, or `app.css` through the fixed `_INDEX`/`_ASSETS` entries, returns 503 JSON `{"error": "ui_asset_missing"}` when the file cannot be read, and `UiAssetHandler.get` raises 404 for any name not in `_ASSETS`; `_load` caches file bytes in a module-level dict that is never invalidated.
- In `core_app/web.py`, `CoreHandler.request_id` echoes an incoming `X-Request-Id` only when it fully matches `[A-Za-z0-9._-]{1,64}` and otherwise mints `uuid.uuid4().hex[:16]`, `set_default_headers` sets every entry in `SECURITY_HEADERS` plus the request id, `write_error` emits JSON `{"error": code, "request_id": ...}` with codes mapped for 400, 401, 403, 404, 405, and 413 and `internal_error` or `http_error` otherwise, and `NotFoundHandler.prepare` always raises 404.

## Connections

- `core_app/static/app.js` depends on `window.fetch` bound once in `init()`, on `EventSource` when available, on DOM element ids `connect`, `token`, `run`, `status-filter`, `search`, `refresh`, `status`, `summary`, `tree`, `detail`, `stack-list`, `stacks-status`, `pool-list`, and `pools-status`, and on the server endpoints `POST /dispatch`, `POST /stream/ticket`, and `GET /stream`; no imports are used.
- `core_app/stream.py` depends on Tornado `IOLoop`, `PeriodicCallback`, and `StreamClosedError`, on `CoreHandler` from `core_app/web.py`, on the `<​repo>/.gsd` directory tree, and on Linux inotify through `ctypes.CDLL(None)` calling `inotify_init1` and `inotify_add_watch`, with a polling fallback driven by `PeriodicCallback` and `run_in_executor`.
- `core_app/ui.py` depends on `CoreHandler` from `core_app/web.py`, on Tornado `web.RequestHandler` and `web.HTTPError`, and on the sibling `core_app/static` directory located via `Path(__file__).parent`.
- `core_app/web.py` depends on Tornado `web.RequestHandler` and `web.HTTPError`, and `log_request` reads an optional `metrics` object from `handler.application.settings` and calls its `observe` method when present.

## Review notes

- When `core_app/static/app.js` changes, check that every new string reaching the DOM still goes through `textContent` or `createTextNode`, that new loaders take a generation guard from the correct `latest()` instance and check `accept()` before mutating state, that 401 responses still route to `signOut`, and that `defaultExpanded`, `flattenTree`, and `nextFocus` still agree on row shape fields such as `id`, `kind`, `label`, `status`, `detail`, `level`, `hasChildren`, `expanded`, `posinset`, `setsize`, and `parentId`.
- When `core_app/stream.py` changes, check that ticket storage stays digest-keyed and single-use, that the debounce callback is scheduled only when none is pending, that watcher loss still falls back to polling and polling still upgrades to inotify, that retry backoff stays capped at `WATCH_RETRY_MAX_S`, and that `stop()` still stops the watcher, cancels the debounce callback, and stops the periodic callback.
- When `core_app/ui.py` changes, check that no request-supplied value is used to build a filesystem path outside the `_ASSETS` whitelist, that the 503 path for a missing asset is preserved, and that any new header does not conflict with the per-handler headers set in `_SECURITY_HEADERS`.
- When `core_app/web.py` changes, check that `write_error` still returns the JSON error shape for Tornado-raised errors, that `log_request` still logs only `request.path` and the fixed field set, and that changes to `SECURITY_HEADERS` or the request-id pattern are applied to every `CoreHandler` subclass consistently.

<!-- openwiki:generated -->

## Files

- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
