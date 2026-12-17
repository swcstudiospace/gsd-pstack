# Phase 43 SUMMARY — Omp live UI served by Core

Delivered (contract: PLAN.md): `core_app/ui.py` (fixed 3-route whitelist, strict headers, 503 on missing asset),
`core_app/static/{index.html,app.css,app.js}`, `pyproject.toml` package-data, `tests/test_core_ui.py`,
`tests/test_core_ui_js.py`, docs in `docs/core/HTTP-BRIDGE.md`, CHANGELOG.

Decisions: polling (2 s while live) over a push channel (q3 default); assets as real files, not Python strings;
data only through the phase 42 authenticated `/dispatch` bridge; token in a closure only.

Evidence:
- Unit/behaviour: 7 UI tests + a node-driven suite exercising the REAL `app.js` against a fake DOM whose
  `innerHTML` / `outerHTML` / `insertAdjacentHTML` throw. Mutations each killed by a named check:
  prototype-key leak in `statusLabel`, dropped `Authorization` header, `credentials:"include"`, label via
  `innerHTML` (2 checks), always-present empty `Detail` line. `app.js` restored byte-identical each time.
- Real browser (headless Chromium) against a real Tornado server and real event logs written by
  `dispatch_events.emit`: unauthenticated/wrong-token/connected states; RUN→UNIT→SUBCOMMAND→WORKBOOK tree with
  glyph+text status; WAI-ARIA keyboard (Down/Right/Left/Enter/Home/End); status filter and search; hostile
  `<img onerror>` error summary rendered inert (0 `<img>`, no script run); token absent from URL, DOM,
  localStorage and sessionStorage and the input cleared; a running run updated to complete with no interaction
  (live polling) and polling stopped; server stopped then Refresh showed "Cannot reach the server" and cleared the tree.

Defects found by the browser pass and fixed before merge (all would have passed the unit tests):
1. First load said "Access denied" before any token was tried (now "Not connected").
2. An empty bordered detail box rendered when nothing was selected (`section.detail:empty{display:none}`).
3. The detail panel kept the previous run's node after switching runs (pure `detailText` + recompute on every draw; node test added).
Known limits: no push channel (polling); the glyph for `parked` (U+23F8) depends on the viewer's font (the word "parked" is always present).
