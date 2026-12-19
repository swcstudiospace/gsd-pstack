# Phase 79 context: preflight gate (v19)

Closes the remaining v17-planner component U9 "preflight fails closed before
any mutation": roadmap present and parseable, state present, registry loadable
and every referenced skill resolvable, required credential NAMES present (values
never printed), GitHub CLI PR path available, optional clean-worktree check.

## Decisions (data shape first)

- Every check is a dict `{id, ok, detail, remedy}`; top-level payload
  `{ok, root, checks, findings}`; findings are `<id>: <detail> (remedy: ...)`.
- Read-only: no writes, no network, only an optional read-only `git status`.
- Registry check reuses `skill_chains.check(root)` (single source of truth)
  and checks `tools.json` first for a clearer error.
- Exit codes 0 ok / 1 findings / 2 usage; `--require-env NAME` repeatable,
  names validated; `--skip-gh` / `--gh-bin PATH`; `--require-clean` with an
  injectable `git_runner` for tests.

## Evidence
- `omp-plugin/scripts/preflight.py`, `tests/test_preflight.py` (16 tests),
  `docs/core/PREFLIGHT.md`, CI `--self-test`.
