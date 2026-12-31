<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/21)","sourcesHash":"0a46e8030bbea458b772c7de3a2006847f1e9e58e541e41f2bb3b60bc2727c24","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py"]} -->
# omp-plugin/scripts (9/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone helpers for planning projection, sync gating, issue synchronisation, and run-lifecycle verification under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/integration_gate.py` exposes `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; its CLI dispatches `project`, `hitl-validate`, `merge-gate`, and `--self-test`.
- `omp-plugin/scripts/issue_sync.py` exposes `sync`, `status`, `dry_run`, `validate_items`, `validate_managed`, `correlation_token`, `sync_status`, `load_state`, `save_state`, `SyncError`, `RateLimited`, `Unavailable`, and the `IssueClient` protocol; its CLI dispatches `sync`, `status`, and `--self-test`, loading injected clients via `make_clients(root)`.
- `omp-plugin/scripts/lifecycle_events.py` exposes `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`; its CLI dispatches `exercise`, `show`, and `verify`.
- `omp-plugin/scripts/lifecycle_fsm.py` exposes `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, `exercise`, and the constants `STATES`, `TERMINAL`, `TRANSITIONS`, `TABLE_VERSION`; its CLI dispatches `exercise` and `digest`.

## Contracts

- In `omp-plugin/scripts/integration_gate.py`, `validate_payload` requires exactly `PAYLOAD_FIELDS` and a status in `SEMANTIC_STATUSES`; `Sub-Issue` requires an integer `notion_step >= 1`, other levels require `None`. A secret-pattern hit sets `payload` to `None` and `error_kind` to `secret_scan_hit` in `project`. `validate_sync_map` rejects missing or unexpected keys at each level, requires `schema_version == 1`, and rejects duplicate `planning_key` values.
- HITL validation in `omp-plugin/scripts/integration_gate.py` recomputes `evidence_digest` and the record `id` from question, option ids, evidence, and source kind; mismatches add `evidence_digest_mismatch` or `id_mismatch`. Evidence paths must resolve under the given root, exist, and match their stored sha256, otherwise `stale_evidence` or `unsafe_evidence_path` is returned. An answered record returns `idempotent_noop` for the same option and `already_answered_conflict` for a different one.
- `evaluate_merge_gate` in `omp-plugin/scripts/integration_gate.py` requires a 40-hex `head_sha`, both `REQUIRED_CHECK_CONTEXTS` successful on that SHA, Muse `score == 5` and `max_score == 5` with `armed is True` and a non-empty `evidence_ref`, rubric `P1`–`P5` present (`P4` may be `pending_post_merge`, others may not), `intent == "land"`, and per-context reruns `<​= 2`; any failure appends a named blocker and returns `eligible: false`.
- In `omp-plugin/scripts/issue_sync.py`, `validate_items` rejects invalid keys, titles over 300 chars, unknown statuses, missing `blocked_reason` for `blocked`/`verification-failed`, and duplicate phase keys. `validate_managed` raises `SyncError` for any payload key outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS`, checked before client calls. `_retry` retries only `RateLimited`/`Unavailable` up to the capped try count with capped exponential backoff; exhausted failures append pending records and processing continues, yielding exit 3.
- In `omp-plugin/scripts/lifecycle_events.py`, events carry `seq`, `prev_digest`, and a `digest` computed over the event without `digest`; the first event chains to `GENESIS`. `_locked_bus` raises `runner.GateRefused` on any parse problem before yielding. `verify_chain` recomputes digests, checks sequence, and cross-checks each transition against the run record and `lifecycle_fsm.TRANSITIONS`.
- In `omp-plugin/scripts/lifecycle_fsm.py`, `TRANSITIONS` declares 15 edges; `done`, `blocked`, and `failed` have no outgoing edges. `exercise` attempts illegal transitions and records whether each was refused with the record file byte-identical.

## Connections

- `omp-plugin/scripts/integration_gate.py` loads secret patterns at runtime from the sibling `quality_gate.py` via `importlib.util`, reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `.planning/run-ledger/sync-map.json`, and otherwise uses stdlib modules.
- `omp-plugin/scripts/issue_sync.py` imports the sibling `fsio` module for `atomic_write_json`, persists state at `<​root>/.gsd/_issuesync/state.json`, and calls injected clients only through `lookup`, `create`, `update`, and `read`.
- `omp-plugin/scripts/lifecycle_events.py` inserts its own directory into `sys.path`, imports `lifecycle_fsm` and `runner`, resolves the bus path through `runner.assert_state_path` to `.gsd/_lifecycle/events.jsonl`, and uses `fcntl.flock` for bus locking.
- `omp-plugin/scripts/lifecycle_fsm.py` imports `runner` and compares its table against `runner.TRANSITIONS` and `runner.TERMINAL`; its exercise paths call `runner.dispatch`, `runner.transition`, and `runner.find_run`.

## Review notes

- Check that any new field in `omp-plugin/scripts/integration_gate.py` appears in `PAYLOAD_FIELDS`, `_SYNC_MAP_*_KEYS`, and digest inputs consistently, since validation is exact-key and digests are canonical-JSON based.
- Check that changes to HITL ordering in `validate_hitl_answer` preserve the record-copy semantics: the input record is deep-copied, never mutated, on both success and refusal paths.
- Check that changes to `omp-plugin/scripts/issue_sync.py` keep allowlist validation ahead of the first client call and keep the lookup-before-create order keyed by `correlation_token`.
- Check that changes to retry logic in `omp-plugin/scripts/issue_sync.py` preserve the try cap, backoff cap, and pending-record deduplication by `(target, entity)`.
- Check that changes to `omp-plugin/scripts/lifecycle_fsm.py` update `TRANSITIONS`, `TERMINAL`, and `TABLE_VERSION` together, and that `check_drift` still compares against `runner`.
- Check that changes to `omp-plugin/scripts/lifecycle_events.py` keep the event appended only after `runner.transition` returns, reading the moved entry from the post-transition record.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
