# Phase 43 PLAN

## Contract

### Routes (core_app/ui.py, registered by make_app)
`GET /ui` and `/ui/` -> `static/index.html`; `GET /ui/app.js`; `GET /ui/app.css`. A fixed three-entry
whitelist; no user-controlled path join. Anything else under `/ui/` -> 404; non-GET -> 405.
Headers on all three: `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self';
connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`,
`Cross-Origin-Resource-Policy: same-origin`; Content-Type `text/html|application/javascript|text/css; charset=utf-8`.
`pyproject.toml`: `[tool.setuptools.package-data] core_app = ["static/*"]`.

### static/index.html
`<html lang="en">`; `<link rel="stylesheet" href="/ui/app.css">`; `<script src="/ui/app.js" defer>`; no inline script/style, no `on*=` attributes.
Landmarks and ids used by app.js: `main`, `h1`; form `#connect` with `#token` (`type=password autocomplete=off`) and a Connect button;
toolbar: `#run` (select), `#status-filter` (select: all/succeeded/failed/running/pending/parked), `#search` (type=search), `#refresh` (button);
`#status` (`role=status aria-live=polite`), `#summary`, `#tree` (`role=tree aria-label="Run tree: run, unit, subcommand, workbook"`), `#detail`.
A `<noscript>` message. All visible text is plain.

### static/app.js (pure functions exported for node tests)
End of file: `if (typeof module === "object" && module.exports) module.exports = { STATUS_LABELS, statusLabel, defaultExpanded, flattenTree, nextFocus, describeView, apiCall, pollDelay, render }; if (typeof document !== "undefined" && document.getElementById) { init }`.
- `statusLabel(s)`: succeeded "✓ succeeded", failed "✗ failed", running "… running", pending "○ pending", parked "⏸ parked", anything else "? unknown" (text always present).
- Tree nodes are those of `run-tree`: `{id, kind: run|unit|subcommand|workbook, label, status|null, detail, depth, children}`.
- `defaultExpanded(tree, totalUnits)` -> `Set<id>`: run and subcommand nodes with children always; unit nodes only when `totalUnits <= 50`.
- `flattenTree(tree, expanded, filter)` -> visible rows in depth-first order, row = `{id, kind, label, status, statusLabel, detail, level(depth+1), hasChildren, expanded, posinset, setsize, parentId}`. `filter = {status: ""|status, text: ""|substring}`: a node is kept if it or any descendant matches (status equality; case-insensitive label substring); when any filter is active, kept ancestors display expanded. Children of a collapsed node are omitted.
- `nextFocus(rows, index, key)` -> `{index, action}`; WAI-ARIA tree keys: ArrowDown/ArrowUp clamp, Home/End, ArrowRight (collapsed parent -> action "expand"; expanded parent -> index+1; leaf -> no-op), ArrowLeft (expanded parent -> action "collapse"; else focus parent row; root -> no-op), Enter/" " -> action "toggle" if hasChildren else null. `action` is null otherwise.
- `describeView({model, error})` -> `{state, message}`; `error = {status}`: 401 -> `unauthorized`, 503 -> `unavailable`, 404 -> `empty`, 0/null/network -> `unreachable`, other non-2xx -> `error`; with a model: `model.state` in `empty|live|complete|partial|error` passes through, unknown -> `error`; no model and no error -> `loading`. Messages are fixed plain-text strings that never include response bodies.
- `pollDelay(state)` -> 2000 for `live`, else `null`.
- `apiCall(fetchFn, token, subcommand, args)` -> Promise<`{ok, status, body}`>; calls `fetchFn("/dispatch", {method:"POST", headers:{"Content-Type":"application/json", "Authorization":"Bearer "+token}, body: JSON.stringify({subcommand, args}), cache:"no-store", credentials:"omit"})`; NEVER rejects (network error -> `{ok:false, status:0, body:null}`; non-JSON body -> `body:null`).
- `render(doc, container, rows, handlers)`: clears and rebuilds with `doc.createElement`/`textContent`/`setAttribute` only (assigning innerHTML/outerHTML or calling insertAdjacentHTML is forbidden); each row `role=treeitem`, `aria-level`, `aria-posinset`, `aria-setsize`, `aria-expanded` only when `hasChildren`, roving `tabindex` (0 on the focused row, -1 elsewhere), text content = glyph/label + `statusLabel` + detail.
- Browser init: Connect reads `#token`, clears the input, keeps the token in a closure only; calls `runs`, fills `#run`, polls `run-tree` (`pollDelay`), announces only state *changes* in `#status`, supports refresh/filter/search, no animation, `prefers-reduced-motion` respected.

## Lanes (file-disjoint)
- U1: `core_app/ui.py`, `core_app/app.py` (add `ui.ui_routes()` to the Application), `pyproject.toml` (package-data)
- U2: `core_app/static/app.js`
- U3: `core_app/static/index.html`, `core_app/static/app.css`
- U4: `tests/test_core_ui.py` (routes/headers/served-structure, Tornado)
- U5: `tests/test_core_ui_js.py` (node behaviour tests with a fake document)

## Success criteria
1. `/ui`, `/ui/app.js`, `/ui/app.css` served with the headers above; traversal/other paths 404; page structure has no inline script/style/handlers and only `/ui/` same-origin assets.
2. In a real browser against a real server and real event logs: unit -> subcommand -> workbook shown with status text, 401/503/empty/live/complete/partial/error states honest, keyboard navigation works, token never appears in URL/DOM/storage.
3. Hostile labels (`<img onerror>`, ANSI, 10k chars) render inert as text (node test with an innerHTML-throwing fake DOM).
4. Full suite, self-tests, catalog_lint, quality gates green; Muse 5/5 + green `foundation`.
