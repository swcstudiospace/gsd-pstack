<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/16)","sourcesHash":"3604f63d9e69393af4c540edd8f49d79fe8f89de8b78b78f76c99054243b440d","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (6/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides stdlib-only command-line and library tooling for synchronising issues, driving and verifying run lifecycles, selecting next lifecycle steps, looping on evidence, and describing tools in manifests.

## Interface

`omp-plugin/scripts/issue_sync.py` exports `sync`, `status`, `dry_run`, `validate_items`, `load_state`, `save_state`, `correlation_token`, `sync_status`, `validate_managed`, `SyncError`, `RateLimited`, `Unavailable`, and `main`; its CLI provides `sync --items FILE --root R [--client FILE.py] [--dry-run] [--now TS]`, `status --root R`, and `--self-test`.

`omp-plugin/scripts/lifecycle_events.py` exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, `exercise`, and `main` with `exercise`, `show [--run ID]`, `verify`, and `--self-test`.

`omp-plugin/scripts/lifecycle_fsm.py` exports `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, `exercise`, and `main` with `exercise [--out FILE]`, `digest`, and `--self-test`.

`omp-plugin/scripts/lifecycle_next.py` exports `observe`, `select`, `integrity_findings`, `apply_decision`, `load_registry_names`, `exit_code`, `ApplyRefused`, and `main`; without `--apply` its CLI writes nothing.

`omp-plugin/scripts/loop_wrapper.py` exports `run_loop`, `format_hitl_evidence`, `LoopError`, `JudgementCriteriaError`, and `DEFAULT_STALL_LIMIT`; its CLI only accepts `--self-test`.

`omp-plugin/scripts/manifest.py` exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, `manifests_from_json`, and `main` with `--tool NAME`, `--all`, `--validate FILE`, and `--self-test`.

## Contracts

`omp-plugin/scripts/issue_sync.py` validates items before any client call or write: keys must match its key pattern, titles must be non-empty and at most 300 characters, phase keys must be unique, `pr_ref` must match `^#\d+$`, and `blocked` or `verification-failed` requires a non-empty `blocked_reason` while other statuses must not carry one. Payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` raise `SyncError` before client calls. It reuses a stored remote id, otherwise calls `lookup` with the correlation token before `create`. `RateLimited` and `Unavailable` are retried up to `max_tries` clamped to 1–10 with sleep `min(0.5 * 2**attempt, 8.0)`; exhausted failures add a deduplicated `pending` record per `(target, entity)`, processing continues, and the result is exit 3 if pending remains. State at `<​root>/.gsd/_issuesync/state.json` requires `schema_version` 1 and is written via a temp file in the same directory plus `os.replace` after each entity and at the end. Notion `Status` differing from the desired status appends a `divergences` entry before `update` overwrites it.

`omp-plugin/scripts/lifecycle_events.py` writes one JSON object per line to `.gsd/_lifecycle/events.jsonl` via `runner.assert_state_path`. Each event has `schema_version`, `seq`, `event_id`, `type`, `run_id`, `tool`, `from`, `to`, `step`, `at`, `actor`, `table`, `note`, `prev_digest`, and `digest`, where `digest` is SHA-256 of canonical JSON excluding `digest` and the first `prev_digest` is `GENESIS`. `_locked_bus` holds an exclusive `flock` and raises `runner.GateRefused` on parse problems before yielding. `drive_transition` calls `runner.transition` first, then appends under the same lock using the moved record entry. `verify_chain` recomputes `seq`, `prev_digest`, and `digest`, and checks `tool`, transition-table membership, table pin for the current version, and that each transition move appears in order in the run record.

`omp-plugin/scripts/lifecycle_fsm.py` declares 7 states, terminal `done`/`blocked`/`failed`, and 15 transition edges. `table_digest` is SHA-256 of canonical JSON of `canonical_table`; `check_drift` compares `TRANSITIONS`, `TERMINAL`, and the state set against `runner`.

`omp-plugin/scripts/lifecycle_next.py` `select` performs no I/O and does not mutate its observation. Precedence is argument validation, integrity findings in `INTEGRITY_ORDER`, blockers, explicit override, then the lifecycle table; names in `DIAGNOSTIC` bypass integrity and blocker refusal. `apply_decision` refuses symlinked `.gsd`, `_dispatch`, or `lifecycle.jsonl` and a dispatch dir resolving outside `<​root>/.gsd/`, dedupes against the last record on `(input_hash, subcommand)`, and writes by temp file, `fsync`, and `os.replace` under a lock when `fcntl` is available.

`omp-plugin/scripts/loop_wrapper.py` requires a non-empty criteria list with unique non-empty ids, `kind == "evidence"`, and callable `evaluate` returning `(met, evidence_string)`; `kind == "judgement"` raises `JudgementCriteriaError` before any body call. `max_iterations` and `stall_limit` must be integers `>= 1` and not `bool`. After each `body(ctx, index)` it evaluates all criteria; all met returns `complete` with `verdicts_ready: True`, exceptions from body, evaluation, or `on_iteration` return `error` with prior iterations kept, `stall_limit` consecutive iterations without exceeding best progress returns `escalated_hitl` even on the final allowed iteration, otherwise exhaustion returns `bound_exhausted`.

`omp-plugin/scripts/manifest.py` validates manifests against `MANIFEST_SCHEMA` including required fields, `NAME_RE` from `tool_registry`, `kind` in `tool`/`workbook`, and nested `inputs`, `verification`, and `entry_point` shapes. `manifests_from_json` raises `ValueError` naming every defect prefixed by manifest index.

## Connections

All six files import only the standard library at module level except for sibling imports. `omp-plugin/scripts/issue_sync.py` receives injected `linear_client` and `notion_client` objects with `lookup`, `create`, `update`, and `read`; the CLI loads them from a `--client` file defining `make_clients(root)`, and without `--client` a non-dry-run `sync` emits `client_unavailable` with exit 3. `omp-plugin/scripts/lifecycle_events.py` inserts its own directory on `sys.path` and imports `lifecycle_fsm` and `runner`, using `runner.find_run`, `runner.transition`, `runner.dispatch`, `runner._now`, `runner.assert_state_path`, `runner.GateRefused`, and `lifecycle_fsm.pin_note`, `TABLE_VERSION`, `table_digest`, `TRANSITIONS`, `FIXTURE_VERDICT`. `omp-plugin/scripts/lifecycle_fsm.py` imports `runner` for `TRANSITIONS`, `TERMINAL`, `transition`, `dispatch`, `find_run`, and `_fixture_registry`. `omp-plugin/scripts/lifecycle_next.py` loads sibling `progress_report.py` as `PR` for `_planning_dir`, `_read_text`, `parse_roadmap`, `parse_state_blocker_bullets`, and `PHASE_DIR_RE`, and reads registry tool names from `tools.json`. `omp-plugin/scripts/manifest.py` loads sibling `tool_registry.py` for `NAME_RE`, `default_registry_path`, `load_registry`, and `tools_by_name`, with registry source `omp-plugin/registry/tools.json`. `omp-plugin/scripts/loop_wrapper.py` has no sibling imports.

## Review notes

Check that any new payload field in `omp-plugin/scripts/issue_sync.py` is added to the relevant allowlist and to state normalisation, that `save_state` still runs per entity, and that pending deduplication keys remain `(target, entity)`. In `omp-plugin/scripts/lifecycle_events.py`, check that `_append` remains the only writer, that new event fields are included in `_digest` coverage and in `verify_chain`, and that `drive_transition` still reads the post-transition record entry. In `omp-plugin/scripts/lifecycle_fsm.py`, check `TRANSITIONS`, `TERMINAL`, and `STATES` together and that `check_drift` still catches divergence from `runner`. In `omp-plugin/scripts/lifecycle_next.py`, check integrity-code ordering, diagnostic bypass scope, `_phase_step` state mapping, and that `observe` stays read-only while `apply_decision` stays confined to `.gsd/_dispatch/`. In `omp-plugin/scripts/loop_wrapper.py`, check stall counting against best progress, the final-iteration stall precedence, and that judgement rejection still precedes the first body call. In `omp-plugin/scripts/manifest.py`, check `MANIFEST_SCHEMA` and `tool_manifest` field mapping together so derived manifests still validate and round-trip.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
