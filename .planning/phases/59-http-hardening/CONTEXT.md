# Phase 59 — HTTP and bridge hardening

## Problem
- The UI issued one `stack-breaker` bridge call per stack (N+1; N=8).
- API responses had no shared security headers and no request body cap; JSON
  responses were cacheable by default.

## Decision
- Add a read-only `stack-breakers` bridge subcommand returning per-stack breaker
  state (or admission check with `now`) in one call, sharing one helper with
  `stack-breaker`.
- UI `loadStacks` fetches `stacks` and `stack-breakers` in parallel.
- Introduce `CoreHandler` (`core_app/web.py`) setting
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`;
  all handlers inherit it. JSON API responses add `Cache-Control: no-store`.
- Add `Config.max_body_bytes` (`CORE_MAX_BODY_BYTES`, default 1 MiB) and reject
  larger JSON bodies with `413 {"error": "request_too_large"}` before parsing.

## Acceptance
1. `POST /dispatch` `stack-breakers` equals per-stack `stack-breaker` results,
   supports `now`, rejects bad `now` (400) and invalid breaker state (503).
2. UI makes one `stack-breakers` call instead of N calls; node source check pins
   it.
3. All HTTP handlers emit the security headers; oversized JSON gets 413 with the
   documented error; `CORE_MAX_BODY_BYTES` validated by `Config.from_env`.
4. Docs (`HTTP-BRIDGE.md`) updated; tests cover each rule.
