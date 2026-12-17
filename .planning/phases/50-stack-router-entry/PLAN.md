# Phase 50 plan

1. `suite_route.py`: add the `workflow-stack` `_ENTRIES` row (after `author-skill`, before
   `lifecycle`) and `"workflow-stack"` to `PRIORITY` (after `author-skill`); extend `self_test`
   with two workflow-stack cases.
2. `suite_route.ts`: mirror the row, PRIORITY entry and self-test cases exactly.
3. `tools.json`: `workflow-stack` tool `suite_entry` -> `"workflow-stack"` (surgical text edit).
4. `command-suite.md`: add `## workflow-stack` coupled-entry section; `SKILL.md`: Suite selection
   row + accurate tool/entry counts; `docs/core/WORKFLOW-STACKS.md`: first-class entry wording.
5. Tests: `test_selection_corpus.py` positive case; `test_suite_route.py` routing + non-steal tests.

Acceptance: `catalog_lint.py` passes (py/ts parity, catalog/skill/router set equality, registry
claim), full suite passes, bare-name loop covers workflo-stack.
