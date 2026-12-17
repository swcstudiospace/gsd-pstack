# Phase 59 plan — HTTP hardening

1. `core_app/bridge.py`: breaker view helper, `_stack_breakers`, register
   `stack-breakers` (auth + config); `_stacks` unchanged shape.
2. `core_app/static/app.js`: parallel `stacks` + `stack-breakers` fetch.
3. `core_app/web.py`: `CoreHandler` security headers; inherit in app/stream/ui
   handlers. `_write_json` sets `Cache-Control: no-store`.
4. `core_app/config.py` + `app.py`: `max_body_bytes` + 413 handling on
   `/dispatch` and checkpoint JSON posts.
5. Tests: bridge stacks, UI JS, core app/config, checkpoint HTTP; docs.
