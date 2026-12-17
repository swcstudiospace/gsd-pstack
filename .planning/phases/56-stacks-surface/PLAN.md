# Phase 56 — Plan

- UI (`core_app/static/index.html`, `app.js`, `app.css`, docs):
  `<section id="stacks">` with `#stack-list` and reuse `#detail`; on connect
  fetch `stacks` then each `stack-breaker`; clicking a stack row fetches
  `stack-plan` and shows steps with workbooks + resources in `#detail`; SSE
  `change` refreshes stacks too; plain textContent only; token stays in closure.
- `workflow_stack.py`: `--now` optional on `check` and `record`; when omitted
  use `datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")` inside
  `main()` only; update docstring/help and `docs/core/WORKFLOW-STACKS.md`.
- New stacks in `omp-plugin/stacks/`: `security-hardening.json`,
  `release-closeout.json`, `migration-wave.json` with real `gsd-core` workflow
  + `plugins` cursor skill + pstack playbook resources; validated by
  `workflow_stack.py validate`.
- Tests: `tests/test_core_ui_js.py` (stack rendering/detail/fallback),
  `tests/test_workflow_stack*` (default now, new stacks validate), existing
  suites green.
- Acceptance: `workflow_stack.py validate` shows 8 stacks ok; node tests pass;
  live browser shows stacks + breaker + plan.
