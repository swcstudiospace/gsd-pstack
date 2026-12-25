<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/16)","sourcesHash":"337922b76ca3693ea39c0c81d95ff1ef070fd9412fee6eb9052aa60235b8089e","sourceSha":"59c8d5f23a11da0f68f3fb33a3ecda1fbaa85fdc","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (6/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone lifecycle, sync, looping, and manifest tooling for Core runs and planning state.

## Interface

`omp-plugin/scripts/issue_sync.py` exports `sync()`, `status()`, `dry_run()`, `validate_items()`, `load_state()`, `save_state()`, `correlation_token()`, `sync_status()`, `validate_managed()`, and exceptions `SyncError`, `RateLimited`, `Unavailable`; its CLI provides `sync`, `status`, and `--self-test`.

`omp-plugin/scripts/lifecycle_fsm.py` exports `canonical_table()`, `table_digest()`, `pin_note()`, `check_drift()`, `declared_edges()`, `exercise()`, `STATES`, `TERMINAL`, `TRANSITIONS`, and `TABLE_VERSION`; its CLI provides `exercise`, `digest`, and `--self-test`.

`omp-plugin/scripts/lifecycle_events.py` exports `bus_path()`, `read_events()`, `drive_transition()`, `record_checkpoint()`, `events_for()`, `verify_chain()`, and `exercise()`; its CLI provides `exercise`, `show`, `verify`, and `--self-test`.

`omp-plugin/scripts/lifecycle_next.py` exports `observe()`, `select()`, `apply_decision()`, `integrity_findings()`, `load_registry_names()`, and `exit_code()`; its CLI accepts `--root`, `--phase`, `--subcommand`, `--registry`, `--apply`, and `--self-test`.

`omp-plugin/scripts/loop_wrapper.py` exports `run_loop()`, `format_hitl_evidence()`, `LoopError`, and `JudgementCriteriaError`; its CLI only supports `--self-test`.

`omp-plugin/scripts/manifest.py` exports `validate_manifest()`, `tool_manifest()`, `workbook_manifest()`, `registry_manifests()`, `manifests_to_json()`, and `manifests_from_json()`; its CLI supports `--tool`, `--all`, `--validate`, and `--self-test`.

## Contracts

`omp-plugin/scripts/issue_sync.py` validates items before any client call, rejects payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` with `SyncError`, reuses stored or looked-up remote ids before creating, retries `RateLimited`/`Unavailable` with capped exponential backoff, records exhausted failures as pending entries, and returns exit codes 0, 1, 2, or 3.

`omp-plugin/scripts/lifecycle_fsm.py` defines fixed states and transitions, computes the table digest from canonical JSON, and reports drift when the live runner table differs.

`omp-plugin/scripts/lifecycle_events.py` appends hash-chained JSONL events with `GENESIS` as the first predecessor, refuses appends when the existing bus does not parse, holds an exclusive file lock during `drive_transition()`, and appends the event after `runner.transition()` persists the move.

`omp-plugin/scripts/lifecycle_next.py` keeps `select()` free of I/O, checks argument validity, integrity, and blockers before explicit overrides or the lifecycle table, allows diagnostic subcommands despite integrity or blocker findings, and makes `apply_decision()` append only outside `.planning/`.

`omp-plugin/scripts/loop_wrapper.py` rejects empty, duplicate, non-evidence, and judgement criteria before calling the body, raises `LoopError` for malformed criteria or evaluation results, and returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`.

`omp-plugin/scripts/manifest.py` validates manifests against `MANIFEST_SCHEMA` and raises `ValueError` from `manifests_from_json()` when any defect is present.

## Connections

`omp-plugin/scripts/issue_sync.py` uses injected Linear and Notion clients with `lookup`, `create`, `update`, and `read`; it contains no transport implementation and optionally loads clients from a file defining `make_clients(root)`.

`omp-plugin/scripts/lifecycle_events.py` depends on `runner` for run records, transitions, timestamps, and state-path validation, and on `lifecycle_fsm` for transition data and table pins.

`omp-plugin/scripts/lifecycle_fsm.py` depends on `runner` for the live transition table and fixture registry.

`omp-plugin/scripts/lifecycle_next.py` loads `progress_report.py` for ROADMAP and STATE parsing and depends on `fsio` for locking and atomic writes.

`omp-plugin/scripts/loop_wrapper.py` has no file or network dependencies in the shown code.

`omp-plugin/scripts/manifest.py` loads `tool_registry` as a sibling module and uses its `NAME_RE`, registry loading, and tool lookup.

## Review notes

Check that changes to `omp-plugin/scripts/issue_sync.py` preserve validation before client calls, adopt-before-create ordering, per-entity state saving, pending-record deduplication, and exit-code mapping.

Check that changes to `omp-plugin/scripts/lifecycle_fsm.py` and `omp-plugin/scripts/lifecycle_events.py` keep the canonical table, runner table, event digest calculation, sequence numbering, and transition-record matching consistent.

Check that changes to `omp-plugin/scripts/lifecycle_next.py` preserve precedence order, diagnostic exceptions, sorted observation lists, escaping of planning text, and deduplication in `apply_decision()`.

Check that changes to `omp-plugin/scripts/loop_wrapper.py` preserve stall precedence over bound exhaustion and keep prior iterations on errors.

Check that changes to `omp-plugin/scripts/manifest.py` keep schema validation, derived fields, and JSON round-trip behaviour aligned.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
