# Phase 83 plan: Core contract spine

1. Write `omp-plugin/scripts/core_contract.py`: MODULE_EXITS golden table,
   OUTCOMES/ROUTES, FAILURE_CLASSES/OUTCOME_CLASS, envelope + validate_envelope,
   module_outcome/module_envelope, route_for_failure, find_secrets/scan_paths/
   redact, CLI (`table`, `envelope`, `scan`, `--self-test`).
2. Write `tests/test_core_contract.py`: golden table frozen test, outcome/route
   completeness, envelope validation rules + reserved fields, failure routing
   (copy safety), secret scan (no value echo, canary occurrences, missing file,
   redact), CLI exit codes + self-test.
3. Run `--self-test`, the tests, `code_quality.py`; wire CI py_compile +
   self-test.
4. Verify exit-code rows against the existing modules' EXIT_* constants.
