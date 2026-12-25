<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/16)","sourcesHash":"4535d586d0a801edbad59b5774ccd8e340117e7c805d3d7de598a82346b64afd","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (6/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides standalone utilities for issue synchronisation, lifecycle recording and selection, evidence looping, and tool description.

## Interface

- `omp-plugin/scripts/issue_sync.py` exports `sync`, `status`, `dry_run`, `validate_items`, `validate_managed`, `correlation_token`, `sync_status`, `load_state`, `save_state`, `blank_state`, `SyncError`, `RateLimited`, `Unavailable`; its `main` dispatches `sync`, `status`, and `--self-test`, and loads injected clients through `make_clients(root)` from a `--client` file.
- `omp-plugin/scripts/lifecycle_events.py` exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`; its `main` provides `show`, `verify`, `exercise`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_fsm.py` exports `STATES`, `TERMINAL`, `TRANSITIONS`, `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, and `exercise`; its `main` provides `digest`, `exercise`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_next.py` exports `observe`, `select`, `integrity_findings`, `apply_decision`, `ApplyRefused`, `exit_code`, and `load_registry_names`; its `main` optionally applies the decision when `--apply` is given.
- `omp-plugin/scripts/loop_wrapper.py` exports `run_loop`, `format_hitl_evidence`, `LoopError`, and `JudgementCriteriaError`; its `main` only runs `--self-test`.
- `omp-plugin/scripts/manifest.py` exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, and `manifests_from_json`; its `main` provides `--tool`, `--all`, `--validate`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/issue_sync.py` rejects payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` with `SyncError` before a client call, returns exit `1` with findings and no writes for invalid items, clamps retry attempts to `1..10`, retries only `RateLimited`/`Unavailable` with capped exponential backoff, deduplicates pending records by `(target, entity)`, and returns exit `3` when pending records remain.
- `omp-plugin/scripts/lifecycle_events.py` writes events with all envelope keys present, sets `seq` from bus length, chains `prev_digest` to the previous `digest` or `GENESIS`, and computes `digest` as SHA-256 of canonical JSON excluding `digest`; `verify_chain` reports sequence, chain, digest, tool, transition-table, record-order, and matching-version pin mismatches.
- `omp-plugin/scripts/lifecycle_fsm.py` declares seven states, terminal `done`/`blocked`/`failed`, and 15 edges; `check_drift` compares its table against `runner.TRANSITIONS` and `runner.TERMINAL`.
- `omp-plugin/scripts/lifecycle_next.py` orders `select` as argument validation, integrity findings, blockers, explicit override, then lifecycle table; diagnostic subcommands bypass integrity and blocked refusals, while `apply_decision` deduplicates against the last record on `(input_hash, subcommand)`.
- `omp-plugin/scripts/loop_wrapper.py` requires a non-empty criteria list with unique non-empty ids, callable evaluators returning `(met, evidence_string)`, and integer bounds `>= 1`; a `judgement` criterion raises `JudgementCriteriaError` before `body` runs, and a stall on the final iteration returns `escalated_hitl` rather than `bound_exhausted`.
- `omp-plugin/scripts/manifest.py` validates manifests against `MANIFEST_SCHEMA`, and `manifests_from_json` raises `ValueError` listing all defects instead of returning malformed manifests.

## Connections

- `omp-plugin/scripts/issue_sync.py` depends on injected Linear/Notion clients with `lookup`, `create`, `update`, `read`, plus `fsio.atomic_write_json` for `<​root>/.gsd/_issuesync/state.json`.
- `omp-plugin/scripts/lifecycle_events.py` depends on `runner` for run records, transitions, timestamps, and state-path gating, and on `lifecycle_fsm` for the transition table and pin.
- `omp-plugin/scripts/lifecycle_fsm.py` depends on `runner.transition`, `runner.dispatch`, and `runner.find_run` in `exercise`.
- `omp-plugin/scripts/lifecycle_next.py` loads `progress_report.py` dynamically for ROADMAP/STATE parsing, uses `fsio` locking and atomic writes for `.gsd/_dispatch/lifecycle.jsonl`, and reads registry names from JSON.
- `omp-plugin/scripts/manifest.py` loads `tool_registry.py` as a sibling module and reuses its `NAME_RE`, registry loading, and default registry path.

## Review notes

- Check payload builders against both allowlists, state normalisation for new record fields, and pending `op`/`key` selection on create versus update failures.
- Check canonical JSON, digest exclusion, flock handling, and that `drive_transition` appends only after `runner.transition` persists.
- Check any `runner` table change against `lifecycle_fsm` drift, edge coverage, and pin format.
- Check `lifecycle_next` precedence, sorted observation output, symlink and resolved-path refusals, and `_role_key` plan/summary pairing.
- Check stall counting resets only on strict progress increase and that `on_iteration` failures preserve recorded iterations.
- Check `manifest` schema and hand-rolled validator behaviour together, especially `_search` handling of `$`, escapes, and character classes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
