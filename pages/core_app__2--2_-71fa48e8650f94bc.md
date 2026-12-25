<!-- openwiki:v1 {"module":"core_app (2/2)","sourcesHash":"529570d219951bdd7f76d5e73ddf3bf5a3cdb76df4b408f3a6aa12f8fea4fd08","sourceSha":"12a1df34f0a09c12b96e021bb9a584b724a02b7a","sources":["core_app/static/app.js","core_app/stream.py","core_app/ui.py","core_app/web.py"]} -->
# core_app (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides the browser UI for viewing dispatch runs, workflow stacks, and workpools, plus the server endpoints that serve that UI and push live updates to it.

Interface

- `core_app/static/app.js` exports, when `module.exports` exists, `STATUS_LABELS`, `statusLabel`, `defaultExpanded`, `flattenTree`, `nextFocus`, `describeView`, `apiCall`, `pollDelay`, `nextDelay`, `render`, `detailText`, `breakerLabel`, `renderStacks`, `stackDetail`, `mergeStackRows`, `stackFailureMessage`, `stacksStatusLine`, `poolRows`, `renderPools`, `poolDetail`, and `poolsStatusLine`; when `document.getElementById` exists it also runs `init()`, which binds the connect form, run selector, filters, refresh, and tree keyboard handling.
- `core_app/stream.py` exports `StreamHub`, `StreamHandler`, and the constants `TICKET_TTL_S`, `MAX_TICKETS`, `POLL_INTERVAL_S`, `KEEPALIVE_S`, `MAX_SCAN_ENTRIES`, `TICKET_COOKIE`, `TICKET_COOKIE_PATH`, `WATCH_DEBOUNCE_S`, and `WATCH_RETRY_MAX_S`; `StreamHub.scan()` is also called externally to drive change detection.
- `core_app/ui.py` exports `ui_routes()`, returning `GET /ui/?` to `UiIndexHandler` and `GET /ui/(app\.js|app\.css)` to `UiAssetHandler`.
- `core_app/web.py` exports `CoreHandler`, `NotFoundHandler`, `SECURITY_HEADERS`, `REQUEST_ID_HEADER`, and `log_request`; `CoreHandler` is the base class used by the handlers in `core_app/ui.py` and `core_app/stream.py`.

Contracts

- In `core_app/static/app.js`, `statusLabel` and `breakerLabel` return the literal `? unknown` for any value not an own key of `STATUS_LABELS` or `BREAKER_LABELS`; `describeView` maps error statuses `401`, `503`, and `404` to `unauthorized`, `unavailable`, and `empty`, non-positive or non-numeric statuses to `unreachable`, other error statuses to `error`, and any model state outside `empty`/`live`/`complete`/`partial`/`error` to `error`. `pollDelay` returns `2000` only for state `live`, and `nextDelay` returns `null` whenever streaming is active.
- `flattenTree` with no filter never traverses collapsed subtrees; with a status or text filter it prunes to matching nodes and their ancestors and forces all kept nodes expanded. `defaultExpanded` expands `run` and `subcommand` nodes unconditionally and `unit` nodes only when the total unit count is at most 50. `apiCall` posts `{subcommand, args}` as JSON to `/dispatch` with `cache: "no-store"` and `credentials: "omit"`, returns `{ok, status, body}` with `body: null` on unparseable JSON, and returns `{ok: false, status: 0, body: null}` on a thrown fetch error.
- `render` builds rows only via `createElement`, `textContent`, and `createTextNode`, sets `role="treeitem"` with `aria-level`, `aria-posinset`, `aria-setsize`, and `aria-expanded` where applicable, and applies a roving `tabIndex`. `init` keeps the token in a closure variable, overwrites the token input on submit, nulls the token and stops the stream on a `401`, and guards async loads with incrementing generation counters (`gen`, `streamGen`, `stacksGen`, `poolsGen`) so stale responses are dropped.
- In `core_app/stream.py`, `mint_ticket` stores only the SHA-256 hex digest of the token with an expiry, prunes expired tickets first, evicts the oldest ticket while at `MAX_TICKETS` (64), and `consume_ticket` rejects non-strings, empty strings, and strings over 256 characters, and removes the ticket on lookup so it can be consumed once; tickets expire after `TICKET_TTL_S` (30.0 s). `StreamHandler.get` clears the ticket cookie before checking it and returns `401` with `{"error": "invalid_ticket"}` when the hub is missing or the ticket is rejected. `broadcast` drops the oldest queued frame on a full queue (maxsize 32) before retrying the enqueue. `signature` returns `None` when `<​repo>/.gsd` is absent and caps counting at `MAX_SCAN_ENTRIES` (5000), setting a `capped` flag in the returned tuple.
- In `core_app/ui.py`, `_ASSETS` whitelists only `app.js` and `app.css`, `UiAssetHandler` raises `404` for any other name, and `_serve` returns `503` with `{"error": "ui_asset_missing"}` when the file cannot be read; `_load` caches file bytes after the first successful read and never invalidates the cache.
- In `core_app/web.py`, `request_id` echoes an incoming `X-Request-Id` only when it fully matches `[A-Za-z0-9._-]{1,64}`, otherwise it mints `uuid4().hex[:16]` and caches the result per handler; `write_error` maps `400`/`401`/`403`/`404`/`405`/`413` to fixed codes, statuses `>= 500` to `internal_error`, and everything else to `http_error`, always with `Cache-Control: no-store`. `NotFoundHandler.prepare` always raises `404`.

Connections

- `core_app/static/app.js` depends on `window.fetch`, `EventSource`, and DOM element ids `connect`, `token`, `run`, `status-filter`, `search`, `refresh`, `status`, `summary`, `tree`, `detail`, `stack-list`, `stacks-status`, `pool-list`, and `pools-status`; it calls `POST /dispatch` with subcommands `run-tree`, `runs`, `stacks`, `stack-breakers`, `stack-plan`, `pools`, and `pool`, `POST /stream/ticket`, and `GET /stream` via `EventSource`.
- `core_app/stream.py` depends on Tornado `IOLoop` and `PeriodicCallback`, Linux inotify through `ctypes`, and the repository `.gsd` directory; it imports `CoreHandler` from `core_app/web.py`.
- `core_app/ui.py` reads files from `core_app/static` beside itself and depends on Tornado; `core_app/web.py` depends on Tornado, the standard logging module, and an optional `metrics` object in application settings with an `observe` method.

Review notes

- Check any change to ticket minting or consumption for the single-use removal, the 256-character bound, the oldest-first eviction, and that the raw token never becomes the storage key; check `StreamHandler.get` still clears the cookie before the hub check.
- Check watcher changes against `_InotifyWatcher._consume` handling of `_IN_Q_OVERFLOW`, `_IN_IGNORED` on the root, and newly created directories, and against the debounce in `_on_watch_change`, which opens a fixed `WATCH_DEBOUNCE_S` window without extending it; verify `_fallback_to_poll` and the poll-to-inotify upgrade in `_apply_signature` still each broadcast at most one extra `change` frame.
- Check changes to `flattenTree`, `defaultExpanded`, and `nextFocus` against both filtered and unfiltered paths, the 50-unit expansion threshold, and focus clamping on empty row lists; check `init` generation guards before trusting any new async loader.
- Check header changes in both `core_app/ui.py` `_SECURITY_HEADERS` and `core_app/web.py` `SECURITY_HEADERS`, since the UI responses set their own set after `CoreHandler.set_default_headers`; check `_REQUEST_ID_RE` before widening accepted request ids, and confirm `log_request` still logs only `request.path`.

<!-- openwiki:generated -->

## Files

- `core_app/static/app.js`
- `core_app/stream.py`
- `core_app/ui.py`
- `core_app/web.py`
