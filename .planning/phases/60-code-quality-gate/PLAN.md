# Phase 60 plan — quality gate

1. `omp-plugin/scripts/code_quality.py` with rules, allowlist markers, CLI,
   self-test.
2. `tests/test_code_quality.py`.
3. Fix violations in `omp-plugin/scripts/lifecycle_next.py`,
   `omp-plugin/scripts/roadmap_crud.py`, `core_app/adapters.py`,
   `omp-plugin/scripts/fanout_dispatch.py`, and annotate intentional swallowed
   exceptions.
4. CI: `.github/workflows/ci.yml` Core tools guard; docs ARCHITECTURE section 9.
