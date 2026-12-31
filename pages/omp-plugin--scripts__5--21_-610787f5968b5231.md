<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/21)","sourcesHash":"e5654f96e993a7885fbceee1e91e53645ffe678598d3666e0e99af4cbbdbd8ce","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/continuum_scenario.py","omp-plugin/scripts/continuum_schema.sql","omp-plugin/scripts/contract_registry.py","omp-plugin/scripts/convergence_guard.py","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/disaster_recovery.py"]} -->
# omp-plugin/scripts (5/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` provides standalone Core conformance drivers, contract and loop guards, shared envelopes, Cursor hand-off tooling, and runner-state recovery utilities.

## Interface

- `omp-plugin/scripts/continuum_scenario.py`: executable with `main(argv)` requiring two output paths; `conf_scenario(graph)` and `proof_scenario(graph)` drive scenarios, write JSON logs, and return `0` only if `FAILURES` is empty, `1` if non-empty, `2` for wrong argument count. Helpers include `check`, `scratch_repo`, `dispatch_run`, and `local_record`.
- `omp-plugin/scripts/continuum_schema.sql`: defines `continuum_graphs`, `continuum_transitions`, `continuum_snapshots`, and `continuum_receipts`, all `CREATE TABLE IF NOT EXISTS` with primary keys on `graph_id`, `(node_id, seq)`, `node_id`, and `receipt_id` respectively.
- `omp-plugin/scripts/contract_registry.py`: exports `ContractError`, `contracts_from_registry`, `load_contracts_file`, `load_surfaces`, `validate_contract`, `validate_all`, `SURFACES`, and CLI `validate` and `--self-test`; verdicts are `ok`, `broken`, or `unverifiable`.
- `omp-plugin/scripts/convergence_guard.py`: exports `guard`, `state_hash`, `oscillating_body`, `converging_body`, `divergent_body`, `FIXTURES`, `DEFAULT_BUDGET`, and CLI `run --fixture` and `--self-test`.
- `omp-plugin/scripts/core_contract.py`: exports `SCHEMA_VERSION`, `EXIT_OK`/`EXIT_FINDINGS`/`EXIT_USAGE`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, `MODULE_EXITS`, `validate_envelope`, `envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, `scrub`, `ContractError`, and CLI `table`, `envelope`, `scan`, `--self-test`.
- `omp-plugin/scripts/cursor_brief.py`: exports `Refused`, `ParsedPlan`, `clean_lines`, `is_injection`, `neutralise`, `redact`, `parse_plan`, `candidate_path`, `extract_paths`, `render_brief`, `find_phase_dir`, `select_plan`, `read_plan`, `classify_paths`, `detect_cursor_surface`, `build`, and CLI `--root`/`--phase`/`--plan`/`--self-test`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: exports `scan_source`, `scan_sources`, `collect_root`, and CLI `--root`, `--input`, `--self-test`; findings use ids `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/unhandled-stream-error`, and `sdk/cloud-without-workspace`.
- `omp-plugin/scripts/disaster_recovery.py`: exports `RecoveryError`, `backup`, `restore`, `verify_backup`, `diff_against_manifest`, `self_test`, `main`, and CLI `backup`, `restore`, `verify`, `--self-test`.

## Contracts

- `omp-plugin/scripts/continuum_scenario.py` appends failed expectations to `FAILURES` in `check`; `dispatch_run` raises `RuntimeError` unless `runner.dispatch` returns `runner.EXIT_OK`.
- `omp-plugin/scripts/continuum_schema.sql` declares `continuum_transitions.seq`, `from_state`, `to_state`, `event`, and `at` as `NOT NULL`.
- `omp-plugin/scripts/contract_registry.py` raises `ContractError` for unnamed tools, unknown `kind`, malformed contracts/surfaces files, and non-list or non-string fields. `validate_contract` returns `broken` for core tools when `registered is None`, when the tool is absent from `registered`, when any required input is present, or when `_path_defects` finds an unconfined `entry_point`, `state_dir`, or playbook; `_confined_file` rejects absolute paths and resolved paths outside `repo`, and `_confined_dir` also rejects the repo root itself. For external surfaces without a snapshot it returns `broken` if path defects exist, otherwise `unverifiable`; a schema-less snapshot entry yields `broken` when `required_inputs` is non-empty or path defects exist, otherwise `unverifiable`.
- `omp-plugin/scripts/convergence_guard.py` raises `ValueError` if `budget <​ 1`; `guard` returns `converged` only when `body` returns `done`, returns an `oscillation` packet when a state hash repeats, and a `budget` packet after `budget` steps. History entries store `copy.deepcopy(state)`.
- `omp-plugin/scripts/core_contract.py` `validate_envelope` requires `schema_version`, `command`, `outcome`, and `exit_code`, checks `schema_version == SCHEMA_VERSION`, pairs exit `0` only with outcome `ok`, checks `MODULE_EXITS` when the command is listed, and requires `error_class` to match `OUTCOME_CLASS` for non-`ok` outcomes and to be null or empty for `ok`. `envelope` and `module_outcome` raise `ContractError` on violation or unknown module/code. `find_secrets` returns kind, offset, length, and digest prefix; `redact` and `scrub` delegate to `_mask_until_stable`, which returns the fixed `[_WITHHELD]` value if masking does not stabilise in 10 passes.
- `omp-plugin/scripts/cursor_brief.py` `select_plan` raises `Refused` for empty or NUL-containing `--plan`, non-`.md` targets, targets outside the phase directory, and any symlinked component; `read_plan` opens with `O_NOFOLLOW` where available and refuses data over `MAX_PLAN_BYTES`. `build` returns `1` when no phase directory or PLAN is found, `2` on `Refused`, `3` when the brief is written but `detect_cursor_surface` is false, else `0`.
- `omp-plugin/scripts/cursor_sdk_scan.py` returns no findings for files whose suffix is not in `ALLOWED_SUFFIXES` or without a code-position `@​cursor/sdk` import in `_has_sdk_import`; `scan_sources` raises `ValueError` for non-object sources or non-string `path`/`text`. `main` returns `2` for missing root or malformed input, `0` otherwise.
- `omp-plugin/scripts/disaster_recovery.py` `backup` raises `RecoveryError` when the source is not a directory, backup and source overlap, any backup-path component is a symlink, the backup directory is non-empty, free space is insufficient, or the source contains a top-level `manifest.json`; on copy failure it removes `backup_dir`. `_load_manifest` validates relative keys, 64-char hex `sha256`, non-negative integer `bytes`, and that `file_count` and `total_bytes` match the entries. `restore` raises `RecoveryError` for overlap, symlinked target components, a backup failing `verify_backup`, or a non-empty target.

## Connections

- `omp-plugin/scripts/continuum_scenario.py` loads sibling `runner.py` as `continuum_scenario_runner` and `continuum_adapter.py` as `continuum_scenario_adapter` via `importlib.util.spec_from_file_location`, sets `os.environ["CONTINUUM_GRAPH"]`, and creates scratch repos under `tempfile.TemporaryDirectory` with `plugins/pstack/skills/poteto-mode/playbooks/fix.md` and `build.md`.
- `omp-plugin/scripts/contract_registry.py` inserts its own directory into `sys.path` and imports `tool_registry`; `main` loads the registry via `tool_registry.load_registry(tool_registry.default_registry_path(args.repo))`.
- `omp-plugin/scripts/core_contract.py`, `omp-plugin/scripts/convergence_guard.py`, `omp-plugin/scripts/cursor_sdk_scan.py`, and `omp-plugin/scripts/disaster_recovery.py` import only standard-library modules in the shown code.
- `omp-plugin/scripts/cursor_brief.py` inserts its own directory into `sys.path`, imports `core_contract` and `fsio`, and calls `fsio.atomic_write` for the brief under `.gsd/cursor-brief/`.
- `omp-plugin/scripts/continuum_schema.sql` is SQL with no code imports in the shown content.

## Review notes

- Check that any new exit path in `omp-plugin/scripts/continuum_scenario.py`, `omp-plugin/scripts/contract_registry.py`, `omp-plugin/scripts/convergence_guard.py`, `omp-plugin/scripts/core_contract.py`, `omp-plugin/scripts/cursor_brief.py`, `omp-plugin/scripts/cursor_sdk_scan.py`, or `omp-plugin/scripts/disaster_recovery.py` preserves the documented return codes and that `check`/`expect` failures still populate the failure list driving the final code.
- Check that changes to `validate_contract` in `omp-plugin/scripts/contract_registry.py` keep the `registered is None`, schema-less snapshot, and path-defect branches returning `broken` or `unverifiable` as above, and that `_confined_file`/`_confined_dir` resolution is still applied on every surface carrying path fields.
- Check that `MODULE_EXITS`, `OUTCOME_CLASS`, and `FAILURE_CLASSES` in `omp-plugin/scripts/core_contract.py` stay consistent, since `validate_envelope` cross-checks all three, and that `find_secrets` output still contains only kind, offset, length, and digest.
- Check that `parse_plan`, `redact`, and `neutralise` ordering in `omp-plugin/scripts/cursor_brief.py` (`redact` before `neutralise` in `build`) is preserved, and that `_mask_code` offset preservation in `omp-plugin/scripts/cursor_sdk_scan.py` still aligns masked and original text.
- Check that `backup` in `omp-plugin/scripts/disaster_recovery.py` still writes `manifest.json` last via a temporary file and replace, and that `_iter_files` still prunes symlinked directories and skips symlinked files.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/continuum_scenario.py`
- `omp-plugin/scripts/continuum_schema.sql`
- `omp-plugin/scripts/contract_registry.py`
- `omp-plugin/scripts/convergence_guard.py`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/disaster_recovery.py`
