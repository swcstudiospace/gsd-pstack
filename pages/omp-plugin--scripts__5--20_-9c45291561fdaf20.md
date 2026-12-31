<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/20)","sourcesHash":"ba4e1553a5e1a51ea7ce0bb5a7a7849dabc7e62b0dc92215be304c83f08b27f1","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/continuum_scenario.py","omp-plugin/scripts/continuum_schema.sql","omp-plugin/scripts/convergence_guard.py","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py"]} -->
# omp-plugin/scripts (5/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains standalone drivers, contract helpers, scanners, and event-log tooling for the Core/continuum workflows in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/continuum_scenario.py` is a CLI executable taking `<​conf-log.json> <​proof-log.json>`; `main()` runs `conf_scenario()` and `proof_scenario()`, writes both logs, and prints the graph names and failures. Its helpers are `check()`, `scratch_repo()`, `dispatch_run()`, and `local_record()`.
- `omp-plugin/scripts/continuum_schema.sql` defines `continuum_graphs`, `continuum_transitions`, `continuum_snapshots`, and `continuum_receipts`.
- `omp-plugin/scripts/convergence_guard.py` exports `guard()`, `state_hash()`, the fixture bodies `oscillating_body`, `converging_body`, and `divergent_body`, and a `run`/`--self-test` CLI via `main()`.
- `omp-plugin/scripts/core_contract.py` exports `ContractError`, `validate_envelope()`, `envelope()`, `module_outcome()`, `module_envelope()`, `failure_class_for_outcome()`, `route_for_failure()`, `find_secrets()`, `scan_paths()`, `redact()`, `scrub()`, and the `table`/`envelope`/`scan`/`--self-test` CLI.
- `omp-plugin/scripts/cursor_brief.py` exports `build()`, `parse_plan()`, `render_brief()`, `find_phase_dir()`, `select_plan()`, `read_plan()`, `classify_paths()`, and a `--root`/`--phase`/`--plan`/`--self-test` CLI.
- `omp-plugin/scripts/cursor_sdk_scan.py` exports `scan_source()`, `scan_sources()`, `collect_root()`, and a `--root`/`--input`/`--self-test` CLI.
- `omp-plugin/scripts/dispatch_events.py` exports `Emitter`, `emit()`, `read_log()`, `list_runs()`, `latest_run_id()`, `reduce_events()`, `load_model()`, `log_path()`, and a `show`/`emit`/`--self-test` CLI.

## Contracts

`continuum_scenario.py` appends every failed `check()` label to the shared `FAILURES` list and exits `0` only when that list is empty, `1` otherwise, and `2` for the wrong argument count; `dispatch_run()` raises `RuntimeError` unless `runner.dispatch` returns `EXIT_OK`.

`convergence_guard.py` raises `ValueError` for `budget <​ 1`, returns `converged` when the body signals done before a repeated hash or budget exhaustion, otherwise returns `oscillation` or `budget` with an adjudication packet; its CLI maps those to `0`, `1`, and usage `2`.

`core_contract.py` requires `schema_version == 1`, pairs exit `0` only with outcome `ok`, requires a matching `error_class` for non-`ok` outcomes, rejects reserved envelope fields, and raises `ContractError` for unknown modules, exit codes, outcomes, or failure classes. `find_secrets()` returns only kind, offset, length, and digest for each hit; `redact()`/`scrub()` iterate substitutions up to ten passes and substitute a fixed withheld marker if the text does not settle.

`cursor_brief.py` refuses symlinked path components, `--plan` values outside the phase directory or not ending in `.md`, and plans larger than `MAX_PLAN_BYTES`; it exits `0` when a brief is written with a Cursor surface, `3` when written without one, `1` when no phase or plan is found, and `2` for usage/path failures. `cursor_sdk_scan.py` produces findings only for `.ts`/`.js`/`.mjs` sources containing a code-position `@​cursor/sdk` import and exits `2` on malformed input or a missing root.

`dispatch_events.py` builds events from an allowlist of fields, drops the whole event on any invalid value, caps lines at `MAX_LINE_BYTES` and logs at `MAX_LOG_BYTES`, and `Emitter.emit()` catches all exceptions and returns `False`. `reduce_events()` deduplicates by `event_id`, reports sequence gaps, and derives `empty`/`live`/`complete`/`partial`/`error` state.

In `continuum_schema.sql`, all creates use `IF NOT EXISTS`; `continuum_transitions` has primary key `(node_id, seq)`, while the other three tables key on `graph_id`, `node_id`, and `receipt_id` respectively.

## Connections

`continuum_scenario.py` loads `runner.py` and `continuum_adapter.py` from its own directory with `importlib`, sets `CONTINUUM_GRAPH` per scenario, and drives them against temporary scratch repositories. `cursor_brief.py` inserts its directory into `sys.path` and imports `core_contract` and `fsio`, using `fsio.atomic_write` for output. `dispatch_events.py` imports `core_contract.SECRET_PATTERNS` and optionally `fcntl`. `core_contract.py`, `convergence_guard.py`, and `cursor_sdk_scan.py` use only the standard library in the code shown; `cursor_brief.py` and `cursor_sdk_scan.py` invoke themselves via `subprocess` in their self-tests. No external caller of these modules is shown in the given source beyond their `__main__` entry points and self-tests.

## Review notes

Check changes to `MODULE_EXITS`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, or `OUTCOME_CLASS` in `core_contract.py` against every CLI exit path in the other scripts. Check changes to secret patterns, `_mask_until_stable`, or `cursor_brief.py`'s extra patterns for new unmasked shapes or non-terminating substitution. Check changes to `dispatch_events.py` validation, sequencing, or reducer deduplication for effects on `events_seen`, `duplicates`, `gaps`, and unit status. Check changes to `cursor_sdk_scan.py` masking or bracket matching against comment/string fixtures. Check changes to `continuum_scenario.py` node names, event sequences, or `check()` labels, since the written JSON logs are the only record of which expectations ran.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/continuum_scenario.py`
- `omp-plugin/scripts/continuum_schema.sql`
- `omp-plugin/scripts/convergence_guard.py`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
