<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"96ae08a7e6b0ea7104d8085f812c5cde4c81853b7de710623aa0eae9b970716b","sourceSha":"f17e9e7029dfe124f2af0757819a121ee92ca669","sources":["core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the browser dispatch run-tree UI, its static file serving, shared Tornado handler behaviour, and SSE live updates.

## Interface

- `core_app/static/app.js` exports, when `module.exports` exists, `STATUS_LABELS`, `statusLabel`, `defaultExpanded`, `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `pollDelay`, `nextDelay`, `render`, `detailText`, `breakerLabel`, `renderStacks`, `stackDetail`, `mergeStackRows`, `stackFailureMessage`, `stacksStatusLine`, `poolRows`, `renderPools`, `poolDetail`, and `poolsStatusLine`. When `document.getElementById` exists it runs `init()`, which binds the `connect`, `token`, `run`, `status-filter`, `search`, `refresh`, `status`, `summary`, `tree`, `detail`, `stack-list`, `stacks-status`, `pool-list`, and `pools-status` elements and calls `POST /dispatch`, `POST /stream/ticket`, and `EventSource("/stream")`.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, and constants `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, `TICKET_COOKIE_PATH`, `WATCH_DEBOUNCE_S`, and `WATCH_RETRY_MAX_S`. `StreamHub` provides `mint_ticket`, `consume_ticket`, `subscribe`, `unsubscribe`, `broadcast`, `change_frame`, `close_all`, `signature`, `scan`, `start`, `stop`, `subscriber_count`, and `watcher_kind`; `StreamHandler.get` reads the hub from `self.settings["stream_hub"]`.
- `core_app/ui.py` exports `ui_routes`, returning `("/ui/?", UiIndexHandler)` and `("/ui/(app\\.js|app\\.css)", UiAssetHandler)`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request`. `CoreHandler` is subclassed by the handlers in `core_app/stream.py` and `core_app/ui.py`.

## Contracts

- In `core_app/static/app.js`, unknown statuses render as `? unknown`; `describeView` maps errors 401, 503, and 404 to `unauthorized`, `unavailable`, and `empty`, non-positive or non-numeric statuses to `unreachable`, and other errors to `error`. Model states outside `empty`, `live`, `complete`, `partial`, and `error` become `error`. Polling is 2000 ms only for `live`, and `nextDelay` returns `null` while streaming. `apiCall` returns `{ok, status, body}`, treating only 200–299 as `ok` and converting fetch or JSON-parse failures to `status: 0, body: null`. The `latest()` gate accepts a reply only when its sequence is not below the last applied sequence; `discard()` invalidates in-flight replies. Rendered row text is assigned through `textContent` or `createTextNode`.
- In `core_app/stream.py`, tickets are stored by SHA-256 hash with a 30-second default TTL, are popped on consumption, reject non-string, empty, or over-256-character tokens, and are pruned on mint and consume; minting evicts earliest-expiring tickets at 64 entries. `StreamHandler` clears the ticket cookie before validation and returns JSON 401 `invalid_ticket` when the hub is missing or consumption fails. Subscriber queues hold 32 frames; a full queue drops its oldest frame before retrying. `close_all` wakes subscribers with `None` and clears them. `signature()` caps scanning at 5000 entries and includes relative paths, sizes, and mtimes in a SHA-256 digest; the first `scan()` only initialises state.
- In `core_app/ui.py`, only `index.html`, `app.js`, and `app.css` are served from the fixed whitelist; an unlisted asset raises 404 and a missing whitelisted file returns 503 `ui_asset_missing`. Responses set CSP `default-src 'none'` with `script-src 'self'`, `style-src 'self'`, and `connect-src 'self'`, plus `no-store`. `_load` caches successful reads for the process lifetime.
- In `core_app/web.py`, `CoreHandler` sets the baseline security headers and `X-Request-Id`; an incoming ID is echoed only on a full match to `[A-Za-z0-9._-]{1,64}`, otherwise a 16-hex-character UUID prefix is generated. `write_error` emits JSON with mapped error codes, or `internal_error` for 5xx and `http_error` otherwise. `NotFoundHandler.prepare` always raises 404.

## Connections

- `core_app/static/app.js` depends on browser `document`, `window.fetch`, and `EventSource`, and on the server endpoints named above; the shown sources contain no server handler minting stream tickets.
- `core_app/stream.py` depends on Tornado `IOLoop`, `PeriodicCallback`, and `StreamClosedError`, stdlib `ctypes` inotify, and `<​repo_root>/.gsd`; it falls back to periodic signature polling when inotify is unavailable, `.gsd` is absent, or the watcher reports `lost`.
- `core_app/ui.py` depends on Tornado and files under `core_app/static`.
- `core_app/web.py` depends on Tornado and, when present in application settings, a `metrics` object with `observe`.

## Review notes

- Check changes to `STATUS_LABELS` order and keys against `showSummary`, filters, and server-provided statuses, and changes to `describeView` or delays against polling and stream state transitions.
- Check token, generation, and selection guards together: `discardReplies`, `signOut`, `latest()`, and the shared `planGen` for stack and pool detail loads.
- Check watcher changes for debounce, retry backoff capped at `WATCH_RETRY_MAX_S`, fallback to polling, and broadcast behaviour on upgrade from polling to inotify.
- Check static changes knowing `_cache` in `core_app/ui.py` never invalidates, and header changes in `core_app/web.py` knowing subclasses may override headers after `set_default_headers`.

<!-- openwiki:generated -->

## Files

- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
