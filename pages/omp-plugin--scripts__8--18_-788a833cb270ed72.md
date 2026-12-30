<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/18)","sourcesHash":"be98f0079fa817e85057215df3aff2f4b69fcebd42023468468cc2b2aa5d5a5d","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (8/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone lifecycle, synchronisation, looping, and manifest utilities for Core runs and planning state.

## Interface

- `omp-plugin/scripts/issue_sync.py` exports `sync()`, `status()`, `dry_run()`, `validate_items()`, `validate_managed()`, `correlation_token()`, `sync_status()`, `load_state()`, `save_state()`, `blank_state()`, and exceptions `SyncError`, `RateLimited`, `Unavailable`; its `main()` provides `sync`, `status`, and `--self-test` commands. Clients supplied to `sync()` must implement `lookup()`, `create()`, `update()`, and `read()`.
- `omp-plugin/scripts/lifecycle_events.py` exports `bus_path()`, `read_events()`, `drive_transition()`, `record_checkpoint()`, `events_for()`, `verify_chain()`, and `exercise()`; its CLI provides `exercise`, `show`, `verify`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_fsm.py` exports `canonical_table()`, `table_digest()`, `pin_note()`, `check_drift()`, `declared_edges()`, and `exercise()`; its CLI provides `digest`, `exercise`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_next.py` exports `observe()`, `select()`, `integrity_findings()`, `apply_decision()`, `load_registry_names()`, and `exit_code()`; `select()` is called by `main()` after `observe()`, and `apply_decision()` is called only for `--apply` when the decision exit code is not 2.
- `omp-plugin/scripts/loop_wrapper.py` exports `run_loop()`, `format_hitl_evidence()`, `LoopError`, and `JudgementCriteriaError`; its CLI only runs `--self-test`.
- `omp-plugin/scripts/manifest.py` exports `validate_manifest()`, `tool_manifest()`, `workbook_manifest()`, `registry_manifests()`, `manifests_to_json()`, and `manifests_from_json()`; its CLI can validate files, print one tool manifest, or derive all registry manifests.

## Contracts

- `omp-plugin/scripts/issue_sync.py` validates items before `sync()` writes state or calls clients; unknown managed payload fields raise `SyncError` during payload construction. It reuses stored remote ids, otherwise calls `lookup()` before `create()`. Retryable `RateLimited` and `Unavailable` failures are retried with capped exponential backoff; exhausted failures add pending records, processing continues, and the result returns exit code 3 if pending records remain.
- `omp-plugin/scripts/lifecycle_events.py` appends hash-chained JSONL events under an exclusive `fcntl.flock`; a bus with parse problems raises `runner.GateRefused` before `drive_transition()` changes a run record. `verify_chain()` checks sequence, digest linkage, recomputed digests, tool identity, transition-table membership, record order, and matching table pins.
- `omp-plugin/scripts/lifecycle_fsm.py` defines seven states, three terminal states, and fifteen declared edges; `check_drift()` compares these values against `runner.TRANSITIONS` and `runner.TERMINAL`.
- `omp-plugin/scripts/lifecycle_next.py` applies argument validation, integrity findings, blockers, explicit override, then the lifecycle table in that order. `apply_decision()` deduplicates against the last record by `input_hash` and `subcommand`, and refuses symlinked or out-of-tree dispatch paths.
- `omp-plugin/scripts/loop_wrapper.py` rejects empty, duplicate, non-callable, or `judgement` criteria before invoking the body. It returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`, preserving recorded iterations on errors.
- `omp-plugin/scripts/manifest.py` validates manifests against `MANIFEST_SCHEMA`; `manifests_from_json()` raises `ValueError` listing defects instead of returning invalid manifests.

## Connections

- `omp-plugin/scripts/issue_sync.py` imports sibling `fsio` for state writes and dynamically loads a client module that must define `make_clients(root)`.
- `omp-plugin/scripts/lifecycle_events.py` depends on `runner` for state-path validation, run lookup, transitions, timestamps, and text cleaning, and on `lifecycle_fsm` for the transition table and pin.
- `omp-plugin/scripts/lifecycle_fsm.py` depends on `runner` for the live transition table, dispatch, transitions, and fixture registry.
- `omp-plugin/scripts/lifecycle_next.py` loads sibling `progress_report.py` for roadmap and state parsing, and uses `fsio` for locking and atomic writes.
- `omp-plugin/scripts/manifest.py` loads sibling `tool_registry.py` for `NAME_RE`, registry loading, and tool lookup.
- `omp-plugin/scripts/loop_wrapper.py` shown here imports only standard-library modules and calls caller-supplied body, criteria, and callback functions.

## Review notes

- Check that changes to managed-field allowlists, status mappings, and validation in `omp-plugin/scripts/issue_sync.py` preserve validation before client calls and pending-record behaviour.
- Check that changes to event fields in `omp-plugin/scripts/lifecycle_events.py` update digest calculation, chain verification, and record matching together.
- Check that any state or edge change in `omp-plugin/scripts/lifecycle_fsm.py` is reflected in drift detection and keeps terminal states without outgoing edges.
- Check precedence, integrity-code ordering, and marker handling in `omp-plugin/scripts/lifecycle_next.py`, especially diagnostic exceptions to integrity and blocker handling.
- Check stall counting in `omp-plugin/scripts/loop_wrapper.py` when progress ties, improves, or reaches completion on the final iteration.
- Check schema, derivation, and JSON round-trip behaviour in `omp-plugin/scripts/manifest.py` together, since `tool_manifest()` output must continue to pass `validate_manifest()`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
