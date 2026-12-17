# Phase 61 — v14 closeout audit

Scope: production hardening from the v13 audit gaps — SSE cookie + inotify
(phase 58), bulk breakers + security headers + body cap (phase 59), deterministic
code-quality gate (phase 60) — plus tracker programming and this closeout
(phase 61). Evidence is from PR #94 (`6a15145`, base phases 58–60) and PR #95
(`34b165a`, review fixes merged with Muse 5/5 and `foundation` green).

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | Single-use ticket in HttpOnly SameSite=Strict Path=/stream cookie; no query ticket; expired/reused rejected; body has no raw ticket | pass | `core_app/app.py` StreamTicketHandler; `core_app/stream.py` StreamHandler; `tests/test_core_stream.py` (cookie attributes, 401 query/missing/reused/expired, set-cookie cleared) |
| 2 | Recursive inotify watcher + debounce + polling fallback + root-loss resilience + polling re-arm; signature detects renames and is lazy-bounded | pass | `core_app/stream.py` `_InotifyWatcher`, `StreamHub` lost-watch fallback/re-arm; `tests/test_core_stream.py` HubWatchTests (subdir create/watch, delete/replace, polling fallback) and rename signature test; review fixes in PR #95 |
| 3 | UI opens EventSource("/stream") after same-origin cookie handshake; token never in URLs | pass | `core_app/static/app.js` openStream; `tests/test_core_ui_js.py` source/flow checks |
| 4 | `stack-breakers` bulk bridge subcommand equals per-stack view; supports `now`; bad now 400; corrupt state/stack 503; empty stacks still validates now; read-only | pass | `core_app/bridge.py` `_breaker_view`, `_stack_breaker`, `_stack_breakers`; `tests/test_core_bridge_stacks.py` (bulk equality, now, empty stacks, invalid stack, corrupt state, symbol -> 503, read-only snapshot incl. pre-existing breaker.json) |
| 5 | UI fetches stacks + stack-breakers in parallel with stale-response guard, failure messages and error/breaker-unavailable status | pass | `core_app/static/app.js` loadStacks/stackFailureMessage/stacksStatusLine; `tests/test_core_ui_js.py` helper + source checks (stacksGen, no per-stack call, Stack plan unavailable) |
| 6 | All handlers emit shared security headers; JSON responses Cache-Control: no-store; body cap 413 `request_too_large` on dispatch/checkpoints/ticket | pass | `core_app/web.py` CoreHandler; `core_app/app.py` `_write_json`, success header, `_reject_oversized_body`; `tests/test_core_hardening.py` (health/version/dispatch/UI headers, 200 + 400 + 413 dispatch, checkpoint 401/400/413, ticket 413, secure cookie flag, resolved repo root) |
| 7 | `code_quality.py` AST/web gate with self-test, tokenized/comment-only rule-specific markers, exit 0/1/2; repo clean; current violations fixed; CI wired; docs | pass | `omp-plugin/scripts/code_quality.py` (10-check self-test, 77 files clean); `tests/test_code_quality.py` (9 tests incl. I/O exit 2, previous-line marker, rule specificity, web equality/+=/string decoy); fixes in lifecycle_next/adapters/roadmap_crud/fanout_dispatch/dispatch_events/sync_ledger/ledger/checkpoint/app/server/stream; `.github/workflows/ci.yml`; `docs/core/ARCHITECTURE.md` §9 |
| 8 | Review findings fixed (phase 58–60 follow-up) | pass | PR #95 head `a5800e7` (merged `34b165a`): default repo root, watcher lost/fallback/re-arm, baseline race, signature digest/rename, lazy scan, disconnect drain, 401 no-store, dispatch 200 no-store, ticket body cap, server cap divergence removed, config nan/inf/blank values, UI race/status/error handling, gate marker/rule/open/path fixes |
| 9 | Docs updated (HTTP-BRIDGE, ARCHITECTURE, phase CONTEXT/PLAN docs) | pass | `docs/core/HTTP-BRIDGE.md`, `docs/core/ARCHITECTURE.md`, `.planning/phases/58..61/` |
| 10 | Trackers programmed for v14 phases and sub-issues | pass with note | Linear SPE-51273 (58), SPE-51276 (59), SPE-51277 (60), SPE-51278 (61) with sub-issues SPE-51280–SPE-51290, all linked to PR #94/#95; Notion Task row `438bc1a0c7ae815d8b8fd49274255738` PR/branch/state updated and graph node rows n1–n8 Linear State synced to Done. See gaps note on incidental blank pages. |
| 11 | ROADMAP/STATE/CHANGELOG updated; closeout PR merged green | pass | this PR; v14 checkboxes marked; STATE decision 38; CHANGELOG v14 entries |

## B. Verification observed

- Targeted suites covering all changed modules (code_quality, core hardening/stream/UI/app/bridge/checkpoint, fanout, roadmap, lifecycle, sync_ledger, dispatch_events): **455 tests OK** (after review fixes).
- `code_quality.py --self-test`: SELF-TEST OK (10 checks); `code_quality.py`: ok (77 files).
- Gates exit 0: tool_registry, run_record scan, catalog_lint, quality_gate self-test/yaml/secrets/links, code_quality self-test/scan; self-tests exit 0: runner, fanout_dispatch, dispatch_events, dispatch_runtree, dispatch_trace, workflow_stack, suite_route (py + TS twin).
- Full suite on PR #94 `foundation`: 2168 tests OK (skipped=8); PR #95 `foundation`: SUCCESS; Muse 5/5 on both #94 and #95.
- Mutation checks (6): app success Cache-Control, config finite check, code_quality web rule, stack-breakers parse_time, UI breaker status all KILLED; root-loss lost flag had two code paths (`IN_DELETE_SELF` and `IN_IGNORED`) — removing one still leaves the other, so the test asserts the observable outcome (fallback to poll) across both paths. Sources restored SHA-256-identical.

## C. Gaps and honest limits

1. Body cap is enforced in handlers with JSON 413 (`/dispatch`, `/checkpoints/*`, `/stream/ticket`). The standalone server uses Tornado's default transport bound as an outer limit; `HTTPServer(max_body_size=...)` was removed because Tornado returns a plain HTTP error before handlers, diverging from the JSON contract. Very large bodies are therefore buffered up to Tornado's 100 MB default before the handler check.
2. Inotify is Linux-only; other platforms use the bounded polling fallback. If `fs.inotify.max_user_watches` is exhausted, watcher start fails and the hub falls back to polling rather than leaving subtrees unwatched.
3. The SSE cookie is `Secure` only when `CORE_COOKIE_SECURE` is enabled (default off for loopback HTTP); set it behind TLS.
4. Polling `signature()` is bounded at `MAX_SCAN_ENTRIES` and includes a path/size/mtime digest for the scanned entries; entries beyond the cap are not digested (inotify is the primary path).
5. UI behaviour is covered by node fake-DOM helper tests and source checks; no full headless-browser E2E was re-run in this milestone (the v13 browser check remains the last live UI run).
6. Review workpool: 3 of 4 read-only review agents could not call `yield` due the session tool policy; their findings were recovered from written reports and all were fixed in PR #95. The fourth agent remained blocked and was superseded.
7. Tracker hygiene: an attempt to create Notion database rows with `create_pages` produced two untitled blank pages in the workspace (the tool ignored the supplied parent/properties shape); they are not linked to the task graph and need user-confirmed trash. All intended Notion updates are on existing rows (Task row + n1–n8); Notion Phase 58–60 rows were not created, while Linear issues/sub-issues were created and linked.
8. Carried from v13: no real `tools.json` entry declares multiple workbooks; 61 original planner step sub-issues remain open; phases 26–28 (Muse provider) remain parked by owner decision 29.
