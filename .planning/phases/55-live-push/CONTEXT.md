# Phase 55 — Live push to the Omp UI (SSE)

## Why
The v10/v12 audit limit "the UI polls every 2 seconds" is the last thing
between the Core bridge and a genuinely live Omp surface. The UI already has
the bridge (`POST /dispatch`), strict CSP (`connect-src 'self'`) and a
closure-held token. Tornado can hold a Server-Sent Events stream per UI tab.

## Decision
- `core_app/stream.py`: per-app `StreamHub` holding one-time short-lived
  stream tickets (opaque `secrets.token_urlsafe`, TTL 30 s, single-use, capped
  at 64) and a subscriber set; a `.gsd` change signature scanner broadcasts
  `event: change` when the repo's `.gsd` tree changes and `: keepalive` lines
  otherwise.
- Two routes in `core_app/app.py`: `POST /stream/ticket` (bearer-authenticated,
  returns `{ticket, ttl_s}`) and `GET /stream?ticket=...` (SSE; 401 on
  missing/unknown/expired/reused ticket; `text/event-stream`, `no-cache`,
  `X-Content-Type-Options: nosniff`).
- `core_app/static/app.js`: after connect, obtains a ticket and opens an
  `EventSource("/stream?ticket=...")`; on `change` it refreshes the current
  run tree and run list; while the stream is open it does not poll every 2 s;
  when EventSource is missing or the stream errors it falls back to the
  existing 2 s poll.
