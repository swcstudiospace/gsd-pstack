# Phase 74 plan

1. `omp-plugin/scripts/agentic_verify.py` (claims -> evidence -> gate state machine).
2. `tests/test_agentic_verify.py` (validation, gating, digest, retry, HITL escalation, CLI, self-test).
3. Wire `--self-test` + py_compile into `.github/workflows/ci.yml`.
4. Docs: `docs/core/V18-COMPONENTS.md`.
