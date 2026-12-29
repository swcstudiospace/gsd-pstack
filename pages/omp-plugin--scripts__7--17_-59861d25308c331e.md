<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/17)","sourcesHash":"be98f0079fa817e85057215df3aff2f4b69fcebd42023468468cc2b2aa5d5a5d","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py","omp-plugin/scripts/lifecycle_next.py","omp-plugin/scripts/loop_wrapper.py","omp-plugin/scripts/manifest.py"]} -->
# omp-plugin/scripts (7/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module contains standalone Python scripts for issue synchronisation, run-lifecycle recording and verification, next-step selection, bounded evidence loops, and tool/workbook manifests.

## Interface

- `omp-plugin/scripts/issue_sync.py` exports `sync`, `status`, `dry_run`, `validate_items`, `correlation_token`, `sync_status`, `validate_managed`, `load_state`, `save_state`, `blank_state`, `SyncError`, `RateLimited`, `Unavailable`, and the `IssueClient` protocol. Its CLI provides `sync`, `status`, and `--self-test`; `sync` callers inject Linear and Notion clients, or load them from a `--client` file defining `make_clients(root)`.
- `omp-plugin/scripts/lifecycle_events.py` exports `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`, with CLI commands `exercise`, `show`, and `verify`.
- `omp-plugin/scripts/lifecycle_fsm.py` exports `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, and `exercise`, with CLI commands `digest` and `exercise`.
- `omp-plugin/scripts/lifecycle_next.py` exports `observe`, `select`, `integrity_findings`, `apply_decision`, `load_registry_names`, and `exit_code`. Its CLI accepts `--root`, `--phase`, `--subcommand`, `--registry`, `--apply`, and `--self-test`.
- `omp-plugin/scripts/loop_wrapper.py` exports `run_loop`, `format_hitl_evidence`, `LoopError`, and `JudgementCriteriaError`; its CLI only accepts `--self-test`.
- `omp-plugin/scripts/manifest.py` exports `validate_manifest`, `tool_manifest`, `workbook_manifest`, `registry_manifests`, `manifests_to_json`, and `manifests_from_json`, with CLI options `--tool`, `--all`, `--validate`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/issue_sync.py` returns exit `1` with findings and performs no sync work when `validate_items` fails. Payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` raise `SyncError` in `validate_managed`; both payloads are built before Linear calls in each entity iteration. Existing state IDs are reused, otherwise `lookup` by correlation token precedes `create`. `RateLimited` and `Unavailable` are retried up to a clamped `max_tries` with capped exponential backoff; exhaustion adds a deduplicated pending record, continues with later entities, and yields exit `3` if pending records remain. State requires `schema_version == 1` on load and is saved after each entity.
- `omp-plugin/scripts/lifecycle_events.py` chains events by `seq`, `prev_digest`, and a SHA-256 `digest` over canonical JSON without the `digest` field, starting from `GENESIS`. `_locked_bus` holds an exclusive `flock` and raises `runner.GateRefused` on parse problems before yielding. `drive_transition` calls `runner.transition` inside that lock, then appends using the newly recorded transition entry. `verify_chain` recomputes digests and checks sequence, chaining, tool, table moves, recorded-move consumption in order, and the current-version table digest.
- `omp-plugin/scripts/lifecycle_fsm.py` defines seven states, three terminal states, and 15 declared edges in `TRANSITIONS`; `check_drift` compares them against `runner.TRANSITIONS`, `runner.TERMINAL`, and the runner state set.
- `omp-plugin/scripts/lifecycle_next.py` makes `select` operate only on the supplied observation, arguments, and registry names. It validates arguments, then applies integrity findings, blockers, explicit override, and the lifecycle table in that order; diagnostic subcommands bypass the integrity and blocked branches as explicit runs. `apply_decision` deduplicates against the last parseable record on `input_hash` and `subcommand`, otherwise appends one record with an incremented `seq`.
- `omp-plugin/scripts/loop_wrapper.py` validates criteria before iterating and raises `JudgementCriteriaError` for any `kind == "judgement"`. It returns `complete`, `error`, `escalated_hitl`, or `bound_exhausted`; stall is checked before loop exhaustion within an iteration, and `error` results retain prior iteration records.
- `omp-plugin/scripts/manifest.py` validates manifests against `MANIFEST_SCHEMA`; `manifests_from_json` raises `ValueError` aggregating all defects rather than returning invalid manifests.

## Connections

- `omp-plugin/scripts/issue_sync.py` depends on the sibling `fsio` module for `atomic_write_json` and on injected clients for all remote operations; no client transport is implemented in the file shown.
- `omp-plugin/scripts/lifecycle_events.py` depends on `runner` for run lookup, transitions, state-path gating, timestamps, and text cleaning, and on `lifecycle_fsm` for the transition table and pin.
- `omp-plugin/scripts/lifecycle_fsm.py` depends on `runner` for the live transition table, dispatch, transitions, and fixture registry.
- `omp-plugin/scripts/lifecycle_next.py` depends on `fsio` for locking and atomic writes, loads `progress_report.py` by file location for planning parsing, and reads `.planning/` files plus `.gsd/_dispatch/` markers and logs.
- `omp-plugin/scripts/loop_wrapper.py` has no file or network dependencies in the code shown; callers supply `body`, criteria evaluators, and context.
- `omp-plugin/scripts/manifest.py` loads sibling `tool_registry` by file location and uses its `NAME_RE`, registry loading, and default registry path.

## Review notes

- Check allowlist, token, status-mapping, and state-field changes in `omp-plugin/scripts/issue_sync.py` against both payload builders, `_normalize_record` asymmetry (`linear_id` for milestone, `linear_issue` for phases), pending deduplication, and per-entity state saves. Confirm Notion divergence handling still only compares `Status` before update.
- For `omp-plugin/scripts/lifecycle_events.py` and `omp-plugin/scripts/lifecycle_fsm.py`, any transition-table change must keep the canonical table, `runner` table, digest, pin note, and `verify_chain` move checks aligned; test corrupt-bus refusal and tamper detection.
- For `omp-plugin/scripts/lifecycle_next.py`, preserve precedence order, sorted observer output, filename and symlink rejection, marker handling, and apply deduplication. The end of `main` was not fully shown, so make no assumption about its final lines.
- For `omp-plugin/scripts/loop_wrapper.py`, test judgement rejection before `body` runs, stall-versus-bound precedence on the final iteration, and malformed evaluator returns.
- For `omp-plugin/scripts/manifest.py`, keep `MANIFEST_SCHEMA`, `_search` handling of `$`, and `tool_manifest` projections consistent with `tool_registry` record shapes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
- `omp-plugin/scripts/lifecycle_next.py`
- `omp-plugin/scripts/loop_wrapper.py`
- `omp-plugin/scripts/manifest.py`
