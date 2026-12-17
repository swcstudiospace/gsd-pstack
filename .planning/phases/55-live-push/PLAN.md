# Phase 55 — Plan

- `core_app/stream.py`: `StreamHub(repo_root, *, ttl_s=30, max_tickets=64,
  keepalive_s=15, poll_interval_s=1.0)`: `mint_ticket(now=None) -> dict`,
  `consume_ticket(ticket, now=None) -> bool`, `subscribe(handler)`,
  `unsubscribe(handler)`, `signature()`, `scan()` (broadcast change on
  signature difference), `start(ioloop)` / `stop()`, `close_all()`.
  Bounded, pruned tickets; path scanning confined to `<repo>/.gsd`.
- `core_app/app.py`: wire hub into app settings; add `StreamTicketHandler`
  (POST, auth via `_require_authorized`) and `StreamHandler` (GET, SSE; writes
  `event: ready`, `event: change`, `: keepalive`; `on_connection_close`
  unsubscribes; `X-Accel-Buffering: no`). Graceful shutdown stops hub.
- `core_app/static/app.js`: `streamTicket` + `EventSource` integration with
  fallback to `pollDelay`; new pure helpers exported for node tests.
- Tests: `tests/test_core_stream.py` (ticket mint/consume/expiry/reuse/cap,
  auth 401 without bearer, hub broadcast on `.gsd` change, SSE stream emits
  `event: change`, poll fallback helper); extend `tests/test_core_ui_js.py`
  for stream/poll behaviour with a fake EventSource; keep existing CSP test.
- Docs: `docs/core/HTTP-BRIDGE.md` UI section (stream contract, ticket auth,
  fallback poll).
- Acceptance: targeted + node tests pass; live server curl shows ticket 200,
  SSE `event: change` on `.gsd` write, 401 for missing/used ticket; real
  browser check.
