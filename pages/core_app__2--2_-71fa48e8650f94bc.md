<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"f9a7970619791a761ccd2f11da6e5ccd5ec6ed80608b18f1daf01bed6cded627","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the browser interface for dispatch runs, workflow stacks, and workpools, together with its static-file serving, shared HTTP handler behaviour, and server-sent live updates.

## Interface

- `core_app/static/app.js` exports `STATUS_LABELS`, `statusLabel`, `defaultExpanded`, `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `pollDelay`, `nextDelay`, `render`, `detailText`, `breakerLabel`, `renderStacks`, `stackDetail`, `mergeStackRows`, `stackFailureMessage`, `stacksStatusLine`, `poolRows`, `renderPools`, `poolDetail`, and `poolsStatusLine` through `module.exports` when present. When `document.getElementById` exists, it calls `init()`, which binds the connect form, run selector, filters, refresh control, and tree keyboard handling.
- `core_app/static/app.js` calls `POST /dispatch` with a JSON `{subcommand, args}` body, `POST /stream/ticket`, and `EventSource("/stream")`. Subcommands used are `run-tree`, `runs`, `stacks`, `stack-breakers`, `stack-plan`, `pools`, and `pool`.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, `TICKET_COOKIE_PATH`, and `WATCH_DEBOUNCE_S`. `StreamHandler.get()` implements `GET /stream`; `StreamHub` provides `mint_ticket`, `consume_ticket`, `subscribe`, `unsubscribe`, `broadcast`, `scan`, `start`, and `stop`.
- `core_app/ui.py` exports `ui_routes()`, returning routes for `/ui/?` and `/ui/(app\.js|app\.css)`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request`. `StreamHandler`, `UiIndexHandler`, and `UiAssetHandler` inherit from `CoreHandler`.

## Contracts

- `core_app/static/app.js` maps unrecognised run and breaker states to `? unknown`; `describeView` maps HTTP 401, 503, and 404 to `unauthorized`, `unavailable`, and `empty`, non-positive or non-numeric statuses to `unreachable`, and other errors to `error`. Polling delay is returned only for state `live`, and `nextDelay` suppresses polling while streaming is active.
- `flattenTree` in `core_app/static/app.js` forces expansion while a status or text filter is active and prunes branches without a matching node or descendant; without a filter, collapsed subtrees are not traversed. `render`, `renderStacks`, and `renderPools` clear their container before appending rows and assign row text through `textContent` or `createTextNode`.
- `apiCall` in `core_app/static/app.js` catches fetch and JSON-parse failures and returns `{ok: false, status: 0, body: null}` or a null body. Asynchronous loads in `init()` use generation counters, and stack or pool detail loads return early when the selected ID changed during the request.
- `StreamHub.consume_ticket` in `core_app/stream.py` rejects non-string, empty, or over-256-character tokens, prunes expired tickets, removes the matched ticket, and returns whether an entry existed. `mint_ticket` prunes expired tickets and evicts entries while the stored count reaches `max_tickets`.
- `StreamHub.broadcast` in `core_app/stream.py` uses queues bounded at 32 entries; on a full queue it discards one queued item and retries once. `signature()` returns `None` when the repository or `.gsd` directory is absent and caps scanning at `MAX_SCAN_ENTRIES`. The first `scan()` establishes the baseline without broadcasting.
- `StreamHandler.get` in `core_app/stream.py` clears the ticket cookie before validation, returns JSON `invalid_ticket` with status 401 when the hub is missing or consumption fails, otherwise writes an initial `ready` event, writes `: keepalive` after `keepalive_s` without a frame, ends on a `None` frame, and unsubscribes in `finally`.
- `core_app/ui.py` serves only `index.html`, `app.js`, and `app.css` from its whitelist; a missing cached file produces status 503 with JSON `ui_asset_missing`, and an unlisted asset name raises HTTP 404.
- `CoreHandler.request_id` in `core_app/web.py` echoes an incoming ID only when it fully matches `[A-Za-z0-9._-]{1,64}`, otherwise it generates 16 hexadecimal characters. `write_error` emits JSON containing `error` and `request_id`; `NotFoundHandler.prepare` always raises HTTP 404.

## Connections

- `core_app/stream.py` depends on Tornado `IOLoop`, `PeriodicCallback`, and `StreamClosedError`, standard-library `ctypes` inotify calls, and `CoreHandler` from `core_app/web.py`. It obtains the hub from `self.settings["stream_hub"]` via `get`.
- `core_app/ui.py` reads files below `core_app/static` beside `core_app/ui.py` and caches their bytes in a module-level dictionary.
- `core_app/web.py` depends on Tornado's `web` module. `log_request` reads `handler.application.settings["metrics"]` when present and calls `observe(route, method, status, seconds)`.
- `core_app/static/app.js` depends on browser globals `window.fetch`, `document`, and optionally `EventSource`; it has no imports in the source shown.

## Review notes

- Check changes to ticket minting, hashing, expiry, capacity, cookie clearing, and single-use consumption in `core_app/stream.py` against the 401 path and the client ticket request in `core_app/static/app.js`.
- Check changes to watcher startup, `lost` handling, debounce, polling fallback, and queue overflow in `core_app/stream.py`, including the transition from polling to inotify after `.gsd` appears.
- Check changes to `flattenTree`, `nextFocus`, expansion state, and generation counters in `core_app/static/app.js` for stale responses overwriting newer run, stack, or pool state.
- Check header changes in both `core_app/ui.py` and `core_app/web.py`, since each defines its own header set applied at different layers.

<!-- openwiki:generated -->

## Files

- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
