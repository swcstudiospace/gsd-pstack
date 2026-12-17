# Phase 58 — SSE transport hardening

## Problem
The v13 audit recorded two SSE limits: the single-use ticket travelled as a
query parameter (`GET /stream?ticket=...`) so a spent ticket could appear in
Tornado's access log, and `StreamHub` polled a full recursive `.gsd` scan every
second with a `MAX_SCAN_ENTRIES` cap that could make the signature blind on a
large tree.

## Decision
- Move the ticket to an `HttpOnly; SameSite=Strict; Path=/stream` cookie set by
  `POST /stream/ticket` (bearer authenticated). `GET /stream` reads and clears
  the cookie only; query-string tickets are rejected. The bearer token still
  never appears in a URL, and the raw ticket is never in a response body.
- Prefer Linux inotify (stdlib `ctypes`, no new dependency) on the `.gsd` tree
  with recursive directory watches, directory-change handling, a short debounce
  and an `IN_Q_OVERFLOW` full-rescan fallback. Keep the signature scanner as the
  deterministic fallback when inotify is unavailable or `.gsd` is absent.
- `signature()` no longer swallows arbitrary exceptions; it handles `OSError`
  per entry and keeps its bounded contract.

## Acceptance
1. `POST /stream/ticket` sets `HttpOnly; SameSite=Strict; Path=/stream` cookie
   and returns `{"ttl_s": …}` only; `GET /stream` with that cookie streams
   `event: ready` then `event: change`; a query ticket returns 401; reused,
   missing or expired cookie returns 401.
2. `StreamHub.start()` uses inotify when available (watching new subdirectories
   and broadcasting once after debounce) and falls back to polling when the
   watcher factory raises. `stop()` closes file descriptors and callbacks.
3. UI opens `new EventSource("/stream")` after the ticket POST with
   `credentials: "same-origin"` and keeps `/stream/ticket` token-free in URLs.
4. Docs (`docs/core/HTTP-BRIDGE.md`) and tests updated.
