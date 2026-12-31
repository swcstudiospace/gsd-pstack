<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/21)","sourcesHash":"12cdd779aa04246f32e425af7bfea6c8b6cc2ed92b0dc7833636e506d665e6ce","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/kill_switch.py","omp-plugin/scripts/lifecycle_events.py"]} -->
# omp-plugin/scripts (9/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python helpers for planning projection, issue synchronisation, dispatch control, and lifecycle event recording.

## Interface

- `omp-plugin/scripts/integration_gate.py`: CLI `project`, `hitl-validate`, `merge-gate`, and `--self-test` via `main()`. Exports `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `run_sync_attempts`, `select_retry_entities`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`.
- `omp-plugin/scripts/issue_sync.py`: CLI `sync`, `status`, and `--self-test` via `main()`. Exports `sync`, `status`, `dry_run`, `validate_items`, `validate_managed`, `correlation_token`, `sync_status`, `blank_state`, `load_state`, and `save_state`; injected clients satisfy `IssueClient` with `lookup`, `create`, `update`, and `read`.
- `omp-plugin/scripts/kill_switch.py`: CLI `engage`, `release`, `safe-mode`, `check`, `status`, and `--self-test` via `main()`. Exports `state_path`, `tombstone_path`, `read_state`, `set_switch`, `set_safe_mode`, and `check_dispatch`.
- `omp-plugin/scripts/lifecycle_events.py`: CLI `exercise`, `show`, `verify`, and `--self-test` via `main()`. Exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`.

## Contracts

- `omp-plugin/scripts/integration_gate.py` exits 0, 1, or 2 for success, refusal/findings, and usage/IO/malformed input. `validate_payload` requires exactly `PAYLOAD_FIELDS`, semantic statuses in `SEMANTIC_STATUSES`, and format checks on `linear_id`, `pr_ref`, and Notion level/step; `validate_sync_map` rejects missing or unexpected keys at each level and duplicate `planning_key` values. A secret scan hit sets `payload` to `None` and reports only pattern names. HITL answers require option membership and fresh evidence; an answered record returns an idempotent result for the same option and `already_answered_conflict` for a different one. `evaluate_merge_gate` requires the exact 40-hex `head_sha` on required checks and the Muse record, Muse score 5/5 with `armed` true and evidence, rubric `P1`-`P5` handling with only `P4` allowed `pending_post_merge`, `intent:"land"`, and reruns at most `MAX_RERUNS_PER_CONTEXT`.
- `omp-plugin/scripts/issue_sync.py` exits 0, 1, 2, or 3 for clean, findings, usage, and degraded pending work. `validate_managed` raises `SyncError` for payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` before client calls. `sync` validates items first, reuses stored IDs or `lookup` results before `create`, retries `RateLimited`/`Unavailable` through injected `sleep` with bounded tries, and appends pending records on exhaustion. `save_state` delegates to `fsio.atomic_write_json`.
- `omp-plugin/scripts/kill_switch.py` exits 0, 1, or 2. `read_state` returns engaged and safe-mode true for unreadable, non-object, missing-boolean, or signature-failing state; a missing primary file falls back to the tombstone, and the higher `flip` counter wins when both are healthy. `check_dispatch` refuses when engaged, and refuses non-dry-run dispatch when safe mode is on. Flips write state before receipts; a receipt failure returns `receipt_error` and `main` returns exit 1 for that case.
- `omp-plugin/scripts/lifecycle_events.py` exits 0, 1, or 2. `_locked_bus` holds an exclusive `fcntl.flock` and raises `runner.GateRefused` on parse problems before callers change records. Events carry `seq`, `event_id`, `prev_digest`, and `digest` computed from canonical JSON without the `digest` field, starting from `GENESIS`. `verify_chain` recomputes digests and sequence, and checks transition events against `runner.find_run` records and `lifecycle_fsm.TRANSITIONS`.

## Connections

- `omp-plugin/scripts/integration_gate.py` loads sibling `quality_gate.py` at runtime for `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder`; reads `.planning/ROADMAP.md`, optional `.planning/STATE.md`, and optional `.planning/run-ledger/sync-map.json`. It executes no transport itself; `run_sync_attempts` calls a caller-supplied `apply_fn`.
- `omp-plugin/scripts/issue_sync.py` imports sibling `fsio`, stores state under `.gsd/_issuesync/state.json`, and loads external clients from a `--client` file defining `make_clients(root)`.
- `omp-plugin/scripts/kill_switch.py` loads sibling `record_signing` and `audit_log` when present, uses `CORE_SIGNING_KEY` or `--key-file`, and stores state under `.gsd/_control/`.
- `omp-plugin/scripts/lifecycle_events.py` inserts its own directory on `sys.path`, imports `lifecycle_fsm` and `runner`, gates the bus path through `runner.assert_state_path`, and writes the bus under `.gsd/_lifecycle/events.jsonl`.

## Review notes

- Check changes to payload, sync-map, HITL, and rubric field sets against every validator and alias (`project_planning`, `plan_sync_entity`, `validate_answer`, `merge_gate`, `programme:muse` to `programme:routing`).
- Check retry, pending, and degraded paths still bound attempts, preserve prior `in-sync` results, and do not create duplicates after lookup or digest-equal upsert.
- Check kill-switch changes preserve fail-closed handling for corrupt, unsigned, and tombstone-only state, and that flips remain locked and receipted after the state write.
- Check lifecycle changes keep the runner as the record writer, keep bus locking around transitions, and keep `verify_chain` aligned with `lifecycle_fsm` table version and digest.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/kill_switch.py`
- `omp-plugin/scripts/lifecycle_events.py`
