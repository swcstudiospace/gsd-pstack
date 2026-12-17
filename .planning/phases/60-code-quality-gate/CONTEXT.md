# Phase 60 — Code quality gate

## Problem
No deterministic gate enforces production Python/JS patterns; `quality_gate.py`
covers docs/workflow/secrets/links only. Two production `assert`s and one
`open()` without encoding exist, and silent `except Exception: pass` blocks are
unlabelled.

## Decision
Add `omp-plugin/scripts/code_quality.py` (stdlib, AST + text rules) scanning
`core_app` and `omp-plugin/scripts` (`*.py`, `core_app/static/*.js|html`):
- Python: `bare-except`, `swallowed-exception`, `mutable-default`,
  `eval-exec`, `shell-true`, `open-without-encoding`, `assert-in-product`.
- Web assets: `dom-html-sink`, `js-eval`.
- Inline allowlist marker `# noqa: code-quality(<rule>)` (Python comments) or
  `/* noqa: code-quality(<rule>) */` (JS/HTML) only; no path-based allowlist.
- `--self-test` seeds each violation in a temp dir and proves clean input passes;
  exit 0 clean, 1 violations, 2 usage/io error.
Fix current violations: add `encoding` to `lifecycle_next.py` lock open, replace
`assert` with explicit raises, annotate the documented predicate `shell=True`,
and annotate intentional best-effort cleanup blocks.

## Acceptance
1. Gate runs clean on the repo; seeded violations are caught by self-test and
   `tests/test_code_quality.py`.
2. CI Core tools guard compiles, self-tests and runs the gate.
3. `docs/core/ARCHITECTURE.md` documents the gate and allowlist rule.
