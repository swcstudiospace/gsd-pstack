<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/19)","sourcesHash":"0a46e8030bbea458b772c7de3a2006847f1e9e58e541e41f2bb3b60bc2727c24","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py"]} -->
# omp-plugin/scripts (8/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This slice of `omp-plugin/scripts` provides projection and gate evaluation, Linear-to-Notion issue synchronisation, and lifecycle transition verification for Core runs.

## Interface

- `omp-plugin/scripts/integration_gate.py` exports `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; its CLI provides `project`, `hitl-validate`, `merge-gate`, and `--self-test`.
- `omp-plugin/scripts/issue_sync.py` exports `sync`, `status`, `dry_run`, `validate_items`, `validate_managed`, `correlation_token`, `sync_status`, `blank_state`, `load_state`, and `save_state`, plus the `SyncError`, `RateLimited`, `Unavailable`, and `IssueClient` types; its CLI provides `sync`, `status`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_events.py` exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`; its CLI provides `exercise`, `show`, `verify`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_fsm.py` exports `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, and `exercise`, together with `STATES`, `TERMINAL`, `TRANSITIONS`, and `TABLE_VERSION`.

## Contracts

`omp-plugin/scripts/integration_gate.py` requires payloads to contain exactly `PAYLOAD_FIELDS`, with status in `SEMANTIC_STATUSES` and identifiers matching its Linear, PR, graph, and SHA patterns. A secret-pattern hit sets `payload` to `None`; other validation errors retain the payload with `payload_valid` false. Sync maps require exact key sets, `schema_version` 1, unique `planning_key` values, and valid nested Notion shapes. HITL records recompute their evidence digest and content-derived `id`; evidence paths must stay under the supplied root and match stored SHA-256 values. An answered record returns an idempotent result for the same option and `already_answered_conflict` for another. `evaluate_merge_gate` requires a 40-hex head SHA, successful same-SHA required checks, a same-SHA Muse score of 5/5 with `armed` true and evidence, `intent` `"land"`, no more than two reruns per context, and rubric entries `P1`–`P5` passing with evidence, except `P4`, which may be `pending_post_merge`.

`omp-plugin/scripts/issue_sync.py` validates items before `sync` proceeds, rejects payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` via `SyncError`, reuses stored IDs or `lookup` results before `create`, and retries only `RateLimited`/`Unavailable` up to the capped try count. Exhausted target failures add deduplicated pending records and yield exit 3; invalid items yield 1 without client processing.

`omp-plugin/scripts/lifecycle_events.py` appends hash-chained JSONL events with sequential `seq`, `prev_digest`, and recomputed `digest`; a corrupt bus raises `runner.GateRefused` before `drive_transition` changes the run. `verify_chain` checks sequence, digests, tool identity, table membership, table-pin digest, and ordered correspondence with recorded transitions. `omp-plugin/scripts/lifecycle_fsm.py` declares 15 edges and terminal states `done`, `blocked`, and `failed`; `check_drift` compares its table with `runner.TRANSITIONS` and `runner.TERMINAL`.

## Connections

`omp-plugin/scripts/integration_gate.py` dynamically loads `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder` from sibling `quality_gate.py`, reads `.planning/ROADMAP.md`, optional `.planning/STATE.md`, and the default `.planning/run-ledger/sync-map.json`, and executes caller-supplied `apply_fn` in `run_sync_attempts`. It uses only the shown standard-library imports for its own operations.

`omp-plugin/scripts/issue_sync.py` imports sibling `fsio` for state writes, persists `.gsd/_issuesync/state.json`, and loads injected clients from a file defining `make_clients(root)`. `omp-plugin/scripts/lifecycle_events.py` depends on `runner` and `lifecycle_fsm` and uses `fcntl` locking; `omp-plugin/scripts/lifecycle_fsm.py` depends on `runner` for transitions, dispatch, fixtures, and drift comparison.

## Review notes

Check changes to canonical JSON ordering, digests, and the `programme:muse` to `programme:routing` alias; phase-mention matching in `_line_mentions_phase`; retry-count handling in `run_sync_attempts`; HITL validation order and non-mutation of input records; and duplicate-check, duplicate-rubric, and rerun handling in `evaluate_merge_gate`. For `omp-plugin/scripts/issue_sync.py`, check pending-record clearing, per-entity state saves, divergence recording, and managed-field validation before client calls. For the lifecycle files, check lock scope in `_locked_bus`, consumption of matched transitions in `verify_chain`, and any divergence between `TRANSITIONS` and `runner`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
