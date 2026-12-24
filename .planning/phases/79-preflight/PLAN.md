# Phase 79 plan

1. `preflight.py` check_root + checks (roadmap, state, registry, credentials,
   pr_path, worktree), CLI, `--self-test`.
2. `tests/test_preflight.py`: valid fixture + real repo, failure paths per
   check, value-not-leaked, CLI exit codes.
3. Docs `docs/core/PREFLIGHT.md`; CI py_compile + self-test.
