<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/19)","sourcesHash":"8b8d62f9219f71dbee6499456da1990a9669a9005a30625205c0639be0598bad","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/continuum_scenario.py","omp-plugin/scripts/continuum_schema.sql","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py"]} -->
# omp-plugin/scripts (5/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides stdlib-only Python CLIs and shared libraries for Core dispatch, event logging, Cursor hand-offs, SDK source scanning, and Continuum ledger conformance.

## Interface

- `omp-plugin/scripts/core_contract.py` exports `envelope`, `validate_envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, `scrub`, and tables `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, `MODULE_EXITS`; its CLI offers `table`, `envelope`, `scan`, and `--self-test`.
- `omp-plugin/scripts/dispatch_events.py` exports `Emitter`, `emit`, `read_log`, `list_runs`, `latest_run_id`, `reduce_events`, `load_model`, and `log_path`; its CLI offers `show RUN_ID|latest`, `emit RUN_ID TYPE`, and `--self-test`.
- `omp-plugin/scripts/dispatch_once.py` exports `dispatch_key`, `index_path`, `load_index`, `save_index`, `dispatch_once`, and `exercise`; its CLI offers `dispatch`, `exercise`, and `--self-test`.
- `omp-plugin/scripts/continuum_scenario.py` is an executable driver invoked as `continuum_scenario.py <​conf-log.json> <​proof-log.json>`; it defines `check`, `scratch_repo`, `dispatch_run`, `local_record`, `conf_scenario`, `proof_scenario`, and `main`.
- `omp-plugin/scripts/continuum_schema.sql` defines `continuum_graphs`, `continuum_transitions`, `continuum_snapshots`, and `continuum_receipts`.
- `omp-plugin/scripts/cursor_brief.py` exports `parse_plan`, `extract_paths`, `render_brief`, `find_phase_dir`, `select_plan`, `read_plan`, `classify_paths`, `detect_cursor_surface`, and `build`; its CLI requires `--root` and `--phase`, with optional `--plan` and `--self-test`.
- `omp-plugin/scripts/cursor_sdk_scan.py` exports `scan_source`, `scan_sources`, and `collect_root`; its CLI accepts `--root`, `--input`, or stdin JSON, plus `--self-test`.

## Contracts

- `omp-plugin/scripts/core_contract.py` raises `ContractError` for invalid envelopes, unknown modules, unknown exit codes, unknown outcomes, and unknown failure classes; `validate_envelope` returns finding strings instead of raising.
- `omp-plugin/scripts/dispatch_events.py` makes `Emitter.emit` and module-level `emit` return `False` on failure without raising to the caller; `read_log` returns an `error` field rather than raising for unreadable, invalid, oversized, symlinked, or non-regular logs.
- `omp-plugin/scripts/dispatch_events.py` validates run ids, unit ids, workbook paths, detail shapes, steps, record ids, durations, and error codes before writing; invalid events are dropped rather than written.
- `omp-plugin/scripts/dispatch_once.py` keys idempotency on the SHA-256 of canonical `{prompt, tool}` JSON; a repeat with a live indexed record returns that record without calling `runner.dispatch` again, while a stale entry falls through to a fresh dispatch.
- `omp-plugin/scripts/continuum_scenario.py` appends failures via `check`, writes both JSON logs, and returns `1` if any expectation failed, `0` only if none failed, and `2` for the wrong argument count.
- `omp-plugin/scripts/cursor_brief.py` raises `Refused` for symlinked path components, plans outside the phase directory, non-`.md` plans, missing plan names, and plans over `MAX_PLAN_BYTES`; `build` maps `Refused` to exit `2`, missing phase or plan to exit `1`, missing Cursor surface to exit `3`, and success to exit `0`.
- `omp-plugin/scripts/cursor_sdk_scan.py` returns no findings for files without a code-level `@​cursor/sdk` import or with a disallowed suffix; malformed source entries raise `ValueError`, and `main` maps input errors to exit `2` while completed scans exit `0`.
- `omp-plugin/scripts/continuum_schema.sql` uses `IF NOT EXISTS` and primary keys on `graph_id`, `(node_id, seq)`, `node_id`, and `receipt_id`.

## Connections

- `omp-plugin/scripts/continuum_scenario.py` dynamically loads sibling `runner.py` and `continuum_adapter.py`, sets `CONTINUUM_GRAPH`, and calls `runner.dispatch`, `runner.transition`, `runner.find_run`, and adapter mirror, drive, state, board, resume, and receipt functions.
- `omp-plugin/scripts/cursor_brief.py` imports `core_contract` and `fsio`, using `core_contract.scrub` and secret patterns plus `fsio.atomic_write`.
- `omp-plugin/scripts/cursor_sdk_scan.py` is used by `omp-plugin/scripts/cursor_brief.py` only as a detected Cursor surface path, not as an imported module.
- `omp-plugin/scripts/dispatch_events.py` imports `core_contract` for secret patterns and defines its own stricter local secret patterns.
- `omp-plugin/scripts/dispatch_once.py` imports `fsio`, `runner`, and `tool_registry`, and stores its index under `runner.assert_state_path(repo, Path(".gsd") / "_dispatch" / "idempotency.json")`.

## Review notes

- Check exit-code changes against the per-file CLI mappings, since `0`, `1`, `2`, and `3` have different meanings across these scripts.
- Check any change to `MODULE_EXITS`, `OUTCOME_CLASS`, `FAILURE_CLASSES`, or envelope keys in `omp-plugin/scripts/core_contract.py` against `validate_envelope` and every importing caller.
- Check path handling in `omp-plugin/scripts/cursor_brief.py`, `omp-plugin/scripts/dispatch_events.py`, and `omp-plugin/scripts/dispatch_once.py` for symlink, containment, regular-file, and state-tree restrictions.
- Check secret handling so findings, logs, and briefs contain digests, kinds, offsets, or markers rather than matched values, and so redaction still runs before neutralisation in `omp-plugin/scripts/cursor_brief.py`.
- Check ordering and deduplication in `omp-plugin/scripts/dispatch_events.py` reducer and in `omp-plugin/scripts/cursor_sdk_scan.py` report sorting, and check idempotency in `omp-plugin/scripts/dispatch_once.py` for parked selections, which mint no run and are not indexed.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/continuum_scenario.py`
- `omp-plugin/scripts/continuum_schema.sql`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
