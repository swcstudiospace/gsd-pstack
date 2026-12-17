# Phase 58 plan — SSE hardening

1. `core_app/stream.py`: cookie constants, inotify watcher (ctypes), debounced
   broadcast, polling fallback, `watcher_kind`, harden `signature()`.
2. `core_app/app.py`: `StreamTicketHandler` sets the cookie; response drops the
   raw ticket; `StreamHandler` reads/clears the cookie only.
3. `core_app/static/app.js`: `EventSource("/stream")` with
   `credentials: "same-origin"` on the ticket POST; remove `streamUrl`.
4. Tests: rewrite `tests/test_core_stream.py` (cookie flow, inotify, fallback);
   update `tests/test_core_ui_js.py`.
5. Docs: `docs/core/HTTP-BRIDGE.md` stream section, `core_app/config.py` docs.
