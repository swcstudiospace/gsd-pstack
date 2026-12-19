# Phase 83 context: Core contract spine (v20)

Closes the v17-planner component U0 "contract spine" and the secret-scan
harness from U2: one place for the cross-module exit-code taxonomy, the
outcome/failure-class routing table, the structured result envelope and the
secret-scan harness the v17..v19 modules share.

## Decisions (data shape first)

- `MODULE_EXITS` is a frozen golden table: module -> exit code -> outcome.
  Each v17..v19 module's EXIT_* constants match its row; codes are additive
  and never reused for another class inside one module.
- `OUTCOMES` / `ROUTES` / `FAILURE_CLASSES` / `OUTCOME_CLASS` name the shared
  vocabulary: transient -> retry (bounded 3), deterministic -> escalate with
  evidence, blocked_on_human -> hitl, config -> preflight_stop.
- `envelope(command, exit, outcome, error_class=..., **fields)` validates the
  five reserved keys (schema_version, command, outcome, exit_code,
  error_class); exit 0 pairs with ok only; non-ok requires a known error_class.
- Secret scan: `find_secrets` reports kind/offset/length/digest only (never
  the value); `scan_paths`, `redact`, `canary`; `GSD_CANARY` is the env canary.
- CLI: `table`, `envelope`, `scan`, `--self-test`; exit 0/1/2.

## Evidence
- `omp-plugin/scripts/core_contract.py`, `tests/test_core_contract.py` (26
  tests), `docs/core/CORE-CONTRACT.md`, CI `--self-test`.
