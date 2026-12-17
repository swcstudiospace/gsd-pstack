# Phase 57 — v13 closeout audit

Scope: governed cue namespace (SPE-48092), Tornado SSE live push with fallback
poll, workflow stacks + breaker + plan surface in the UI, wall-clock default for
breaker `--now`, and three new cross GSD-Core/Cursor stacks. Every verdict cites
evidence observed in this milestone.

## A. Criteria to evidence

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | `tools.json` records a governed `cue_namespace`; every cue is `[pattern, weight, family]` allocated from it | pass | PR #92 `effdeaa` (`daff5aa`, `d8c7fbe`): root `cue_namespace` version 1 governed_by SPE-48092 with 6 families; 126 cues / 46 tools carry family; `tests/test_cue_namespace.py::RealRegistryTests` |
| 2 | Validator rejects missing namespace, unknown family, disallowed weight, duplicate pattern, 2-tuple cue, unallocated family, bad version/governed_by/weights | pass | `tool_registry.py` `validate_registry` + self-test (21 checks); `ValidatorRejectTests` (15 tests) |
| 3 | Runner labels carry the family; every selection outcome logs mode/tool/score/cues/rationale | pass | `runner.py` `score_tool` `cue:<family>:<pattern>`; `SelectionLogOutcomeTests` covers explicit, explicit_first_token, autonomous, fallback, ambiguous park, programme-shape park |
| 4 | `POST /stream/ticket` + `GET /stream?ticket=...` SSE; missing/unknown/expired/reused ticket 401; `.gsd` change broadcasts `event: change` | pass | `core_app/stream.py`, `core_app/app.py`; `tests/test_core_stream.py` (11 tests); live curl: ready + change, 401 reuse/missing |
| 5 | UI opens stream without bearer in URL; refreshes on change; falls back to poll | pass | `app.js` `streamUrl`/`nextDelay`/EventSource; `tests/test_core_ui_js.py` check; real Chrome CDP: ticket fetch + run-list update on `.gsd` change while run complete (no poll) |
| 6 | UI lists stacks with steps + breaker state and shows selected plan (steps/workbooks/resources) | pass | `index.html` `#stacks`, `renderStacks`/`stackDetail`; node UI JS tests; real Chrome CDP: 8 stacks, 8 `closed` labels, plan-build-ship detail shows workbook + gsd-workflow |
| 7 | `workflow_stack.py check|record` default `--now` to current UTC; explicit `--now` deterministic | pass | `workflow_stack.py` `utc_now()` used only in `main()`; `TestWallClockDefault` (2 tests) + existing explicit-now tests |
| 8 | New cross GSD-Core/Cursor stacks validate with real resources | pass | `omp-plugin/stacks/{security-hardening,release-closeout,migration-wave}.json`; `workflow_stack.py validate` ok, 8 stacks; updated count tests |
| 9 | Merged via PR with green CI and Muse 5/5 | pass | PR #92 `foundation` SUCCESS, Ultralight Muse Review 5/5, merged as `effdeaa` |
| 10 | Tests not weakened | pass | New tests: `test_cue_namespace.py` (297 lines), `test_core_stream.py` (195 lines), UI JS check, breaker wall-clock tests, stack list count updates only where the contract grew (5 -> 8 stacks, cue tuple 2 -> 3) |

## B. Verification matrix

- Targeted suites green (after last edit): 98 tests (stream, cue namespace, tool registry, selection log, catalog lint, core UI, UI JS); 74 tests (core app, bridges, breaker); 29 tests (workflow stack); 24 tests (dispatch trace); 11 tests (stream after ticket simplification); 36 tests (cue namespace + tool registry). CI `foundation` ran the full suite on PR #92 and passed.
- Gates exit 0: `tool_registry.py`, `run_record.py scan`, `catalog_lint.py`, `quality_gate.py --self-test/yaml/secrets/links`.
- Self-tests exit 0: runner, fanout_dispatch, dispatch_events, dispatch_runtree, dispatch_trace, workflow_stack, suite_route (py + node TS twin).
- Mutation checks: 15 mutants — 14 killed; 1 equivalent (redundant `expires > now` removed since prune already enforces expiry; the prune mutant was then killed). Sources restored SHA-256-identical.
- Real artifact checks: live Tornado server on a demo repo (copied scripts/registry/stacks/resources) — `POST /stream/ticket` 200, `curl` SSE `event: ready` + `event: change` after `.gsd` write, reused/missing ticket 401; headless Chrome 153 via CDP — 8 stacks rendered, three new stacks with step chains and `closed` breaker labels, stack detail plan with workbook/resources, `/stream/ticket` requested, SSE-pushed run list update.

## C. Gaps and honest limits (not hidden)

1. Local full-suite run was starved by host load (~88) and aborted after ~25 minutes; the full suite gate is CI `foundation` on PR #92 (SUCCESS). Targeted suites cover every changed module.
2. The SSE ticket travels as a query parameter (`/stream?ticket=...`) because EventSource cannot set headers; it is single-use, 30 s TTL, stored hashed and consumed before the stream opens, and the bearer token is never in a URL. Tornado's access log can record the request URI of the initial stream request (spent ticket).
3. `StreamHub` polling scans `<repo>/.gsd` every second (bounded to 5000 entries) while the server runs; signature is (count, newest mtime_ns, total size, capped) — content rewrite with identical size within one mtime tick is theoretically possible but mtime_ns granularity makes it negligible.
4. UI stacks list is refreshed on connect/refresh/SSE change; breaker states are read per stack (N+1 calls, N=8) and not live-ticked independently.
5. Carried from earlier milestones: no real `tools.json` entry declares more than one workbook; single bearer token loopback; `--now` default reads wall clock only in the CLI wrapper; 61 planner step sub-issues remain open.

## D. Trackers

Existing rows only (no new Notion rows or Linear issues): Notion Task row
`438bc1a0c7ae815d8b8fd49274255738` updated with PR #92/branch/status; Linear
SPE-48092 marked Done (governed cue namespace shipped) and SPE-50880 linked to
PR #92/#93 and closed at v13 completion.
