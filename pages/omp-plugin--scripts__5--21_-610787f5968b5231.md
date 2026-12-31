<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/21)","sourcesHash":"8d3be478bc38aaabef266cb62c9394633a9db329302aba32862d0d9e08f40b24","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/continuum_scenario.py","omp-plugin/scripts/continuum_schema.sql","omp-plugin/scripts/convergence_guard.py","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py","omp-plugin/scripts/cursor_sdk_scan.py","omp-plugin/scripts/disaster_recovery.py"]} -->
# omp-plugin/scripts (5/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains standalone drivers, shared contract helpers, read-only scanners, recovery tooling, and ledger DDL under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/continuum_scenario.py`: executable with `main(argv)` requiring two log-path arguments. It defines `check`, `scratch_repo`, `dispatch_run`, `local_record`, `conf_scenario`, and `proof_scenario`, and writes the conformance and proof logs as JSON.
- `omp-plugin/scripts/continuum_schema.sql`: `CREATE TABLE IF NOT EXISTS` statements for `continuum_graphs`, `continuum_transitions`, `continuum_snapshots`, and `continuum_receipts`.
- `omp-plugin/scripts/convergence_guard.py`: exports `state_hash`, `guard`, the `oscillating_body`, `converging_body`, and `divergent_body` fixtures, `FIXTURES`, and `main`. Its CLI provides `run --fixture` and `--self-test`.
- `omp-plugin/scripts/core_contract.py`: exports `ContractError`, `validate_envelope`, `envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, `scrub`, and the `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, and `MODULE_EXITS` tables. Its CLI provides `table`, `envelope`, `scan`, and `--self-test`.
- `omp-plugin/scripts/cursor_brief.py`: exports `Refused`, `clean_lines`, `is_injection`, `neutralise`, `redact`, `parse_plan`, `candidate_path`, `extract_paths`, `render_brief`, `find_phase_dir`, `select_plan`, `read_plan`, `classify_paths`, `detect_cursor_surface`, `build`, and `main`. Its CLI requires `--root` and `--phase`, with optional `--plan` and `--self-test`.
- `omp-plugin/scripts/cursor_sdk_scan.py`: exports `scan_source`, `scan_sources`, `collect_root`, and `main`. Its CLI accepts `--root`, `--input`, or stdin JSON, plus `--self-test`.
- `omp-plugin/scripts/disaster_recovery.py`: `__all__` is `RecoveryError`, `backup`, `restore`, `verify_backup`, `self_test`, and `main`. Its CLI provides `backup`, `restore`, `verify`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/continuum_scenario.py` appends failed expectations to the shared `FAILURES` list, copies that list into both output logs, and returns `1` if it is non-empty, `0` otherwise, and `2` for the wrong argument count. It checks refused `LAND` events, no-op `verifying` mirrors, terminal `landed` states, hold origins, preserved gate questions, and a proof board of length two.
- `omp-plugin/scripts/continuum_schema.sql` declares primary keys on `continuum_graphs.graph_id`, `continuum_transitions(node_id, seq)`, `continuum_snapshots.node_id`, and `continuum_receipts.receipt_id`.
- `omp-plugin/scripts/convergence_guard.py` raises `ValueError` when `budget <​ 1`. `guard` hashes each state with the first 16 hex characters of SHA-256 over sorted-key JSON, deep-copies states into history, returns `converged` only when the body signals done, returns `oscillation` when a hash repeats, and otherwise returns `budget` after the budget is exhausted.
- `omp-plugin/scripts/core_contract.py` validates envelope schema version, command, outcome, exit code, and error-class pairing, raising `ContractError` for invalid envelopes, unknown modules, unknown exit codes, unknown outcomes, and unknown failure classes. `find_secrets` records kind, offset, length, and a 12-character digest prefix instead of the matched value. `_mask_until_stable` makes at most 10 masking passes and returns the fixed withheld marker if masking does not settle.
- `omp-plugin/scripts/cursor_brief.py` refuses symlinked path components, plans outside the phase directory, non-`.md` plans, empty or NUL-containing plan arguments, and plans larger than `MAX_PLAN_BYTES`. It drops lines matching `INJECTION_RE`, redacts before neutralising, clips extracted text, and returns exit codes `0`, `1`, `2`, or `3` according to whether a brief was written, no plan was found, usage was invalid, or no Cursor surface was detected.
- `omp-plugin/scripts/cursor_sdk_scan.py` only reports findings for `.ts`, `.js`, or `.mjs` sources that import `@​cursor/sdk` in code after strings and comments are masked. Its exported scan functions sort findings, and `main` returns `2` for missing roots or malformed input and `0` after a completed scan.
- `omp-plugin/scripts/disaster_recovery.py` raises `RecoveryError` for overlapping source and backup locations, symlink components in fresh locations, non-empty backup or restore targets, reserved top-level `manifest.json` in a source, insufficient free space, invalid manifest entries, traversing manifest keys, and hash mismatches. On backup failure it removes the partial backup directory.

## Connections

- `omp-plugin/scripts/continuum_scenario.py` loads sibling `runner.py` and `continuum_adapter.py` with `importlib.util` and calls their dispatch, transition, mirroring, event-driving, receipt-seeding, node-state, and board functions.
- `omp-plugin/scripts/cursor_brief.py` inserts its own directory into `sys.path`, imports `core_contract` and `fsio`, uses `core_contract.scrub` and secret patterns during redaction, uses `fsio.atomic_write` for output, and checks for a `.cursor/` directory or `cursor_sdk_scan.py` to detect a Cursor surface.
- `omp-plugin/scripts/cursor_sdk_scan.py`, `omp-plugin/scripts/convergence_guard.py`, `omp-plugin/scripts/core_contract.py`, and `omp-plugin/scripts/disaster_recovery.py` import only Python standard-library modules in the shown code.
- `omp-plugin/scripts/convergence_guard.py` references `loop_wrapper.py` only in its module docstring; the shown code does not import it.

## Review notes

- Check changes to `MODULE_EXITS`, envelope validation, and failure-class routing in `omp-plugin/scripts/core_contract.py` against callers that rely on exact exit-code and outcome pairing.
- Check any change to secret patterns or masking in `omp-plugin/scripts/core_contract.py` and `omp-plugin/scripts/cursor_brief.py` for values formed across replacement boundaries, truncated key blocks, and canary-containing replacements.
- Check changes to `omp-plugin/scripts/cursor_sdk_scan.py` masking, bracket matching, and argument splitting for offset preservation, because findings map masked offsets back to original lines.
- Check changes to `omp-plugin/scripts/disaster_recovery.py` manifest validation, path-overlap checks, and symlink checks together; backup, verify, and restore share `_load_manifest` and `diff_against_manifest`.
- Check changes to `omp-plugin/scripts/continuum_scenario.py` expectations as a set, since `FAILURES` is global across both scenarios and a failure in the conformance graph also affects the proof log and final exit code.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/continuum_scenario.py`
- `omp-plugin/scripts/continuum_schema.sql`
- `omp-plugin/scripts/convergence_guard.py`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
- `omp-plugin/scripts/cursor_sdk_scan.py`
- `omp-plugin/scripts/disaster_recovery.py`
