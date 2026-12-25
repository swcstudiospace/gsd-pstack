<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"5b40099ee726293ef59b0763dff472f886d774468d9b7e7adfcf040db22f4401","sourceSha":"c6eebc7bcfb2d37380d99f562645655fd7b2bc41","sources":["core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part implements the browser UI and its static-serving, shared-handler, and live-update backend for viewing dispatch runs, workflow stacks, and workpools.

## Interface

- `core_app/static/app.js` conditionally exports `STATUS_LABELS`, `statusLabel`, `defaultExpanded`, `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `pollDelay`, `nextDelay`, `render`, `detailText`, `breakerLabel`, `renderStacks`, `stackDetail`, `mergeStackRows`, `stackFailureMessage`, `stacksStatusLine`, `poolRows`, `renderPools`, `poolDetail`, and `poolsStatusLine` via `module.exports`; when `document.getElementById` exists it also runs the internal `init()`, which wires the connect form, run selector, filters, refresh button, and tree keyboard handling.
- `core_app/static/app.js` internal loaders call `POST /dispatch` with subcommands `runs`, `run-tree`, `stacks`, `stack-breakers`, `stack-plan`, `pools`, and `pool`; `openStream` calls `POST /stream/ticket` and then constructs `EventSource("/stream")`.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, and constants `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, `TICKET_COOKIE_PATH`, `WATCH_DEBOUNCE_S`, and `WATCH_RETRY_MAX_S`; `StreamHandler.get` serves the SSE stream.
- `core_app/ui.py` exports `ui_routes`, returning `(/ui/?, UiIndexHandler)` and `(/ui/(app\.js|app\.css), UiAssetHandler)`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request(handler)`.

## Contracts

- `core_app/static/app.js`: `describeView` maps error status `401` to `unauthorized`, `503` to `unavailable`, `404` to `empty`, non-positive or non-numeric status to `unreachable`, and other errors to `error`; model states other than `empty`, `live`, `complete`, `partial`, or `error` also map to `error`. `pollDelay` returns `2000` only for `live`; `nextDelay` returns `null` while streaming. `apiCall` catches fetch and JSON-parse failures and returns `{ok: false, status: 0, body: null}` or a `null` body. The `latest()` gate applies a reply only when its sequence number is not below the highest already applied, and `discard()` invalidates all in-flight replies. Rendering builds rows with `textContent` and `createTextNode`, sets tree ARIA attributes, and restores focus by row id where handlers supply it.
- `core_app/stream.py`: tickets are stored as SHA-256 hex digests with expiry, pruned on mint and consume, capped by evicting the earliest-expiring entry at `MAX_TICKETS`, and removed on consume; tokens that are not strings, are empty, or exceed 256 characters are rejected. `StreamHandler.get` clears the ticket cookie before validation and returns `401 {"error": "invalid_ticket"}` when the hub is missing or consumption fails. Subscriber queues are bounded at 32; on overflow `broadcast` drops the oldest queued frame before retrying once. `signature()` caps scanning at `MAX_SCAN_ENTRIES` and includes relative paths, sizes, and mtimes in a SHA-256 digest.
- `core_app/ui.py`: only `index.html`, `app.js`, and `app.css` are reachable through the fixed maps; unknown asset names raise `404`, and a whitelisted file that cannot be read returns `503 {"error": "ui_asset_missing"}`. Loaded bytes are kept in a module-level `_cache` with no eviction in the shown code.
- `core_app/web.py`: an incoming request id is echoed only when it fully matches `[A-Za-z0-9._-]{1,64}`, otherwise a 16-character hex id is minted and cached per handler. `write_error` emits JSON `{"error", "request_id"}` with mapped codes for 400, 401, 403, 404, 405, and 413, `internal_error` for other 5xx, and `http_error` otherwise. `NotFoundHandler.prepare` always raises `404`.

## Connections

- `core_app/static/app.js` depends on DOM ids `connect`, `token`, `run`, `status-filter`, `search`, `refresh`, `status`, `summary`, `tree`, `detail`, `stack-list`, `stacks-status`, `pool-list`, and `pools-status`, plus `window.fetch` and optionally `EventSource`.
- `core_app/stream.py` depends on Tornado `IOLoop`, `PeriodicCallback`, and `StreamClosedError`, on `CoreHandler` from `core_app/web.py`, and on `<​repo>/.gsd`; it uses Linux inotify through `ctypes` when available and otherwise periodic signature polling.
- `core_app/ui.py` depends on Tornado and reads files from `core_app/static` beside `core_app/ui.py`.
- `core_app/web.py` depends on Tornado, the standard logging module, and an optional `metrics` object in application settings with an `observe(route, method, status, seconds)` method.

## Review notes

- Check that any new DOM insertion in `core_app/static/app.js` still goes through `textContent` or `createTextNode`, that token changes still call `discardReplies()` and `stopStream()`, and that stack and pool plan loads still share `planGen` while respecting `detailOwner` and the 401 sign-out path.
- Check that polling remains armed only through `nextDelay`, that stream `open`, `change`, and `error` handlers still ignore events from a superseded `EventSource`, and that focus restoration in `draw` and `repaint` still handles a removed row.
- Check that ticket minting still stores only the digest, enforces TTL and the cap, and that `consume_ticket` remains single-use; verify watcher loss, queue overflow, and the inotify-to-poll fallback still broadcast or keepalive as coded.
- Check that `core_app/ui.py` adds no request-derived filesystem path, that `core_app/web.py` keeps the request-id pattern and JSON error shape, and that `log_request` still logs only the path rather than query, headers, or body.

<!-- openwiki:generated -->

## Files

- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
