# Phase 43 — Omp live UI served by Core

## Why
Phase 39 gave terminal/static views of which subcommand and workbook each fan-out unit was
bound to. Phase 42 exposed the data over Tornado (`run-tree`, `events`, `runs`, bearer-gated).
This phase serves a live, accessible browser view from the same app so an operator can watch
unit -> subcommand -> workbook binding and state without re-running a CLI.

## Locked inputs
- Tornado app only; no new dependency, no JS build step, no framework. Plain ES2020 + CSS.
- Data only through `POST /dispatch` with `Authorization: Bearer` (phase 42). The page shell
  and assets are public but contain no run data.
- The token lives only in a JS closure: never URL, never storage, never a DOM attribute.
- Strict CSP: `script-src 'self'; style-src 'self'` (no inline script/style); every untrusted
  string reaches the DOM only via `textContent` (innerHTML/outerHTML/insertAdjacentHTML never used).
- Visual language reuses phase 39 (`dispatch_runtree._CSS`): status is text + glyph, never colour alone.
- Substrate rule (v5 decision 3): missing/failed data is shown honestly (unauthorized,
  unavailable, unreachable, empty, partial), never as success.

## Assumptions (recorded, non-blocking)
- "Live" = polling `run-tree` every 2 s while the run state is `live` (no push channel; q3 default: stored logs first).
- Large run threshold = 50 units (same as `dispatch_runtree.LARGE_THRESHOLD`).
- Assets live in `core_app/static/` and are read once; packaging adds `package-data`.
