<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/19)","sourcesHash":"ba4e1553a5e1a51ea7ce0bb5a7a7849dabc7e62b0dc92215be304c83f08b27f1","sourceSha":"fe6245fe5a0a425567e2923e2f656b67e5c231dc","sources":["omp-plugin/scripts/continuum_scenario.py","omp-plugin/scripts/continuum_schema.sql","omp-plugin/scripts/convergence_guard.py","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py"]} -->
# omp-plugin/scripts (5/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` provides standalone drivers, contract helpers, event logging, scanners, and a ledger schema for Core workflow execution.

## Interface

- `omp-plugin/scripts/continuum_scenario.py`: CLI taking `<​conf-log.json> <​proof-log.json>`; functions `conf_scenario(graph)`, `proof_scenario(graph)`, `check(cond, label)`, `scratch_repo()`, `dispatch_run()`, and `main(argv)`. It loads sibling `runner.py` and `continuum_adapter.py` by file path via `_load()`.
- `omp-plugin/scripts/continuum_schema.sql`: DDL for `continuum_graphs`, `continuum_transitions`, `continuum_snapshots`, and `continuum_receipts`.
- `omp-plugin/scripts/convergence_guard.py`: `guard(body, initial, budget=50)`, `state_hash(state)`, fixture bodies `oscillating_body`, `converging_body`, `divergent_body`, plus CLI `run --fixture ...` and `--self-test`.
- `omp-plugin/scripts/core_contract.py`: `envelope()`, `validate_envelope()`, `module_outcome()`, `module_envelope()`, `failure_class_for_outcome()`, `route_for_failure()`, `find_secrets()`, `scan_paths()`, `redact()`, `scrub()`, and CLI subcommands `table`, `envelope`, `scan`, `--self-test`. Tables include `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, and `MODULE_EXITS`.
- `omp-plugin/scripts/cursor_brief.py`: `build(root, phase, explicit_plan)`, `parse_plan(lines)`, `render_brief()`, `select_plan()`, `find_phase_dir()`, and CLI `--root/--phase/--plan/--self-test`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: `scan_source(path, text)`, `scan_sources(sources)`, `collect_root(root)`, and CLI `--root/--input/--self-test`.
- `omp-plugin/scripts/dispatch_events.py`: `Emitter.emit()`, module-level `emit()`, `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, `load_model()`, and CLI `show`/`emit`/`--self-test`.

## Contracts

- `continuum_scenario.py` appends failed expectations to `FAILURES` via `check()`; `main()` returns `2` unless exactly two log paths are given, writes both JSON logs, and returns `1` if `FAILURES` is non-empty, else `0`.
- `continuum_transitions` uses `PRIMARY KEY (node_id, seq)`; `continuum_snapshots` and `continuum_receipts` key by `node_id` and `receipt_id` respectively. All creates are `IF NOT EXISTS`.
- `convergence_guard.guard()` raises `ValueError` for `budget <​ 1`. It returns `converged`, `oscillation`, or `budget` outcomes; non-converged results include a `packet` with history, and oscillation packets include `cycle` sliced from the first-seen step.
- `core_contract.envelope()` raises `ContractError` when `validate_envelope()` reports findings, when reserved fields are passed as extra fields, or when module/outcome lookups fail. `find_secrets()` reports `kind`, `offset`, `length`, and `digest` for matches; `_mask_until_stable()` iterates at most 10 passes and returns the withheld marker if text does not settle.
- `cursor_brief.build()` returns exit codes `1` for missing phase/PLAN, `2` via `Refused` for disallowed paths or oversized plans, `3` when no Cursor surface is detected but the brief is written, and `0` otherwise. `read_plan()` refuses files larger than `MAX_PLAN_BYTES`.
- `cursor_sdk_scan.scan_source()` returns no findings unless the suffix is in `ALLOWED_SUFFIXES` and an SDK import is found in code-masked text. `scan_sources()` raises `ValueError` for non-dict sources or non-string `path`/`text`.
- `dispatch_events.Emitter.emit()` and module `emit()` catch exceptions and return `False` on invalid input or write failure. `read_log()` returns an `error` field instead of raising. `reduce_events()` deduplicates by `event_id`, sorts by `(seq, event_id)`, and computes `state` as `empty`, `live`, `complete`, `partial`, or `error`.

## Connections

- `continuum_scenario.py` depends on `runner` and `adapter` modules loaded from the same directory, calling `runner.dispatch`, `runner.transition`, `runner.find_run`, and adapter functions `mirror_dispatch`, `mirror_transition`, `mirror_park`, `drive_event`, `node_state`, `resume_blocked_run`, `seed_receipt`, `node_id_for`, and `board`.
- `cursor_brief.py` imports `core_contract` and `fsio`, using `core_contract.SECRET_PATTERNS`, `core_contract.scrub`, and `fsio.atomic_write`.
- `dispatch_events.py` imports `core_contract.SECRET_PATTERNS` to build its local `_SECRETS` tuple.
- `convergence_guard.py`, `core_contract.py`, and `cursor_sdk_scan.py` use only the standard library in the shown imports. `continuum_schema.sql` defines storage consumed conceptually by the continuum ledger described in `continuum_scenario.py` through the adapter calls.

## Review notes

- Check exit-code changes against callers: `0/1/2` is reused with different meanings across files, and `cursor_brief.py` adds `3`, `continuum_scenario.py` uses `1` for accumulated failures, and `dispatch_events.py` maps `show` states to `0/1`.
- When changing `core_contract.MODULE_EXITS`, `OUTCOMES`, or envelope validation, re-check `dispatch_events.py` secret handling and `cursor_brief.py` redaction paths that import from it.
- When changing event fields in `dispatch_events.py`, verify both `_build_fields()` on write and `_validate_event()`/`reduce_events()` on read, plus the `14-key` versus `steps`-extended envelope paths shown in the code.
- When changing `cursor_sdk_scan.py` masking or bracket matching, re-run its clean/traps/no-import fixtures; findings depend on masked offsets aligning with original text.
- When changing `continuum_scenario.py` node names, verdict dicts, or adapter call order, verify the recorded `drive` entries still match the `check()` labels for guard, holds, block, repropose, and proof nodes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/continuum_scenario.py`
- `omp-plugin/scripts/continuum_schema.sql`
- `omp-plugin/scripts/convergence_guard.py`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
