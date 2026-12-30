<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/19)","sourcesHash":"8271dd13b6838eff2badede397bca3322914477cd27167e7907aa4497f023710","sourceSha":"684ed2eacd244924684db936f6ec454eb66cced3","sources":["omp-plugin/scripts/continuum_scenario.py","omp-plugin/scripts/continuum_schema.sql","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/dispatch_events.py","omp-plugin/scripts/dispatch_once.py"]} -->
# omp-plugin/scripts (5/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Core tooling for contract validation, secret scanning, deterministic hand-offs, event logging, idempotent dispatch, and Continuum conformance driving.

## Interface

- `omp-plugin/scripts/continuum_scenario.py`: `main(argv)` expects two log paths and writes JSON logs; `conf_scenario(graph)` and `proof_scenario(graph)` drive runs; `check`, `scratch_repo`, `dispatch_run`, and `local_record` are internal helpers called by those scenarios.
- `omp-plugin/scripts/continuum_schema.sql`: defines tables `continuum_graphs`, `continuum_transitions`, `continuum_snapshots`, and `continuum_receipts`, all `CREATE TABLE IF NOT EXISTS` with primary keys on `graph_id`, `(node_id, seq)`, `node_id`, and `receipt_id`.
- `omp-plugin/scripts/core_contract.py`: exports `SCHEMA_VERSION`, `EXIT_OK`/`EXIT_FINDINGS`/`EXIT_USAGE`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, `MODULE_EXITS`, `SECRET_PATTERNS`, `ContractError`, `validate_envelope`, `envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, `scrub`, and CLI subcommands `table`, `envelope`, `scan`, plus `--self-test`.
- `omp-plugin/scripts/cursor_brief.py`: exports `build(root, phase, explicit_plan)`, `parse_plan`, `clean_lines`, `neutralise`, `redact`, `extract_paths`, `render_brief`, `find_phase_dir`, `select_plan`, `read_plan`, `classify_paths`, `detect_cursor_surface`, `Refused`, and CLI `--root`/`--phase`/`--plan`/`--self-test`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: exports `scan_source(path, text)`, `scan_sources(sources)`, `collect_root(root)`, and CLI `--root`/`--input`/`--self-test`.
- `omp-plugin/scripts/dispatch_events.py`: exports `Emitter` with `emit(type, **fields)`, module-level `emit`, `read_log`, `list_runs`, `latest_run_id`, `reduce_events`, `load_model`, `log_path`, and CLI `show`/`emit` plus `--self-test`.
- `omp-plugin/scripts/dispatch_once.py`: exports `dispatch_key(prompt, explicit)`, `index_path`, `load_index`, `save_index`, `dispatch_once(repo, registry, prompt, explicit)`, `exercise`, and CLI `dispatch`/`exercise`/`--self-test`.

## Contracts

- `omp-plugin/scripts/core_contract.py`: `validate_envelope` returns findings for missing fields, wrong `schema_version`, empty `command`, unknown `outcome`, negative or non-int `exit_code`, `exit_code 0` paired with non-`ok`, module table mismatch, and mismatched `error_class`; `envelope` raises `ContractError` on reserved-key collision or any finding. `module_outcome` and `route_for_failure` raise `ContractError` for unknown module, code, outcome, or class. `find_secrets` raises `ContractError` for non-string text or empty non-`None` canary; `redact` returns non-string input unchanged; `_mask_until_stable` returns `[redacted:unstable]` after 10 unstable passes or when the canary appears in its replacement.
- `omp-plugin/scripts/cursor_brief.py`: `select_plan` raises `Refused` for empty or NUL-containing `--plan`, non-`.md` suffix, resolution outside the phase directory, or any symlink component checked by `_no_symlinks`; `read_plan` opens with `O_NOFOLLOW` where available and raises `Refused` above `MAX_PLAN_BYTES` (1 MiB). `build` maps `Refused` to exit 2, missing phase/PLAN to exit 1, and returns exit 3 when `warnings` is non-empty.
- `omp-plugin/scripts/cursor_sdk_scan.py`: `scan_source` returns `[]` for suffixes outside `.ts`/`.js`/`.mjs` or without an in-code `@​cursor/sdk` import detected via `_mask_code` and `_has_sdk_import`; `_auth_missing` returns `False` when the masked text references the env key, when an identifier object cannot be resolved, or on top-level spread. `scan_sources` raises `ValueError` for non-dict sources or non-string `path`/`text`; `_sources_from_parsed` raises `ValueError` for other JSON shapes; `main` returns 2 on `OSError`/`ValueError`.
- `omp-plugin/scripts/dispatch_events.py`: `Emitter.emit` catches all exceptions and returns `False`; `_emit` returns `False` for invalid run id, unknown type, invalid fields from `_build_fields`, encoded line above `MAX_LINE_BYTES`, non-regular or multi-link file, lock timeout, or log above `MAX_LOG_BYTES`. `read_log` never raises and reports problems in `error`. `reduce_events` deduplicates by `event_id`, keeping the lexicographically smallest canonical form, and derives `state` as `error`/`empty`/`partial`/`live`/`complete` from read errors, unsupported versions, gaps, orphans, and finished status.
- `omp-plugin/scripts/dispatch_once.py`: `dispatch_once` returns the stored run when `runner.find_run` and tool lookup succeed, otherwise falls through to `runner.dispatch`; it writes the index only when `work_order` is present in the result.
- `omp-plugin/scripts/continuum_scenario.py`: `dispatch_run` raises `RuntimeError` when `runner.dispatch` does not return `runner.EXIT_OK`; `check` appends failures to `FAILURES`; `main` returns 2 unless exactly two arguments are given, else 1 if `FAILURES` is non-empty.

## Connections

- `omp-plugin/scripts/continuum_scenario.py` loads `runner.py` and `continuum_adapter.py` from its own directory via `importlib.util` in `_load`, sets `CONTINUUM_GRAPH` in `os.environ`, and reads the fixture registry from `runner._fixture_registry()`.
- `omp-plugin/scripts/cursor_brief.py` inserts its directory into `sys.path`, then imports `core_contract` for `SECRET_PATTERNS` and `scrub`, and `fsio` for `atomic_write`.
- `omp-plugin/scripts/dispatch_events.py` inserts its directory into `sys.path`, imports `core_contract.SECRET_PATTERNS` excluding `bearer_token`, and optionally imports `fcntl`.
- `omp-plugin/scripts/dispatch_once.py` inserts its directory into `sys.path` and imports `fsio`, `runner`, and `tool_registry`; its index path is gated through `runner.assert_state_path`.
- `omp-plugin/scripts/core_contract.py` and `omp-plugin/scripts/cursor_sdk_scan.py` import only standard-library modules in the shown code.

## Review notes

- Check changes to `MODULE_EXITS`, `OUTCOMES`, `OUTCOME_CLASS`, and `FAILURE_CLASSES` in `omp-plugin/scripts/core_contract.py` for consistency, since `validate_envelope` cross-checks all of them.
- Check any change to `SECRET_PATTERNS`, `_SECRETS`, or the redaction loops in `omp-plugin/scripts/core_contract.py`, `omp-plugin/scripts/cursor_brief.py`, and `omp-plugin/scripts/dispatch_events.py`, since each file layers additional patterns over the shared table.
- Check offset preservation in `_mask_code` in `omp-plugin/scripts/cursor_sdk_scan.py`, since bracket matching and line numbers depend on masked text having the same length as the input.
- Check seq assignment, locking, and tail handling in `Emitter._emit` and `_tail_state` in `omp-plugin/scripts/dispatch_events.py`, and the deduplication and gap logic in `reduce_events`.
- Check symlink, containment, and size guards in `omp-plugin/scripts/cursor_brief.py` (`_no_symlinks`, `_contained`, `read_plan`) whenever path handling changes.
- Check that `omp-plugin/scripts/continuum_scenario.py` expectations still match the return shapes of `runner` and `continuum_adapter` calls, which are loaded dynamically and not shown here.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/continuum_scenario.py`
- `omp-plugin/scripts/continuum_schema.sql`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/dispatch_events.py`
- `omp-plugin/scripts/dispatch_once.py`
