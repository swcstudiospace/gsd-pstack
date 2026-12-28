<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/17)","sourcesHash":"0a46e8030bbea458b772c7de3a2006847f1e9e58e541e41f2bb3b60bc2727c24","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/lifecycle_events.py","omp-plugin/scripts/lifecycle_fsm.py"]} -->
# omp-plugin/scripts (6/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone, caller-driven helpers for planning projection, issue synchronisation, and Core run lifecycle recording and verification in `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/integration_gate.py`: CLI `main()` with `--self-test` and subcommands `project`, `hitl-validate`, and `merge-gate`. Exported functions include `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `run_sync_attempts`, `mint_hitl_record`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`.
- `omp-plugin/scripts/issue_sync.py`: CLI `main()` with `--self-test`, `sync`, and `status`. Exported functions include `sync`, `status`, `dry_run`, `validate_items`, `validate_managed`, `sync_status`, `correlation_token`, `load_state`, `save_state`, and `blank_state`.
- `omp-plugin/scripts/lifecycle_events.py`: CLI `main()` with `--self-test`, `exercise`, `show`, and `verify`. Exported functions include `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`.
- `omp-plugin/scripts/lifecycle_fsm.py`: CLI `main()` with `--self-test`, `exercise`, and `digest`. Exported functions include `canonical_table`, `table_digest`, `pin_note`, `check_drift`, `declared_edges`, and `exercise`.

## Contracts

- `omp-plugin/scripts/integration_gate.py` validates payloads against a fixed field set and status set, validates sync maps against fixed key sets, and refuses secret-bearing entities by emitting no payload. Projected entities without a sync-map row are reported as unmapped rather than assigned identifiers. HITL evidence paths must remain under the supplied root and match stored SHA-256 values; answered records accept only the same option as an idempotent no-op and reject a different option. Merge-gate eligibility requires the exact head SHA across required checks and the Muse record, a 5/5 armed Muse score, rubric handling for P1–P5, `intent: "land"`, and re-run counts within budget. Exit codes are 0, 1, and 2.
- `omp-plugin/scripts/issue_sync.py` rejects payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` before client calls, reuses existing remote IDs or correlation-token lookups before creating, retries only `RateLimited` and `Unavailable` with bounded backoff, and continues after exhausted retries by recording pending work. Validation findings return exit 1; pending records return exit 3.
- `omp-plugin/scripts/lifecycle_events.py` appends JSONL events under an exclusive file lock, refuses writes when the existing bus does not parse, chains each event digest to the previous digest, and performs runner transitions before appending transition events. `verify_chain` recomputes sequence, digests, tool identity, transition legality, table pins, and correspondence with run records.
- `omp-plugin/scripts/lifecycle_fsm.py` defines seven lifecycle states, three terminal states, and fifteen declared transitions. Its exercise drives every declared edge and records whether illegal attempts were refused without changing the run record bytes.

## Connections

- `omp-plugin/scripts/integration_gate.py` reads `.planning/ROADMAP.md`, optionally `.planning/STATE.md` and a sync map, and loads `_SECRET_PATTERNS` from the sibling `quality_gate.py` at runtime. Its sync-attempt helper calls only the caller-supplied `apply_fn`.
- `omp-plugin/scripts/issue_sync.py` imports sibling `fsio` for state writes and receives Linear and Notion behaviour through injected clients exposing `lookup`, `create`, `update`, and `read`; CLI execution loads those clients from a file defining `make_clients(root)`.
- `omp-plugin/scripts/lifecycle_events.py` imports sibling `runner` and `lifecycle_fsm`, resolves the bus path through `runner.assert_state_path`, and uses `runner` for run lookup, transitions, timestamps, and text cleaning.
- `omp-plugin/scripts/lifecycle_fsm.py` imports sibling `runner` and compares its table with `runner.TRANSITIONS` and `runner.TERMINAL` in `check_drift`.

## Review notes

- Check that any new payload, sync-map, HITL, or merge-gate field updates every validator, alias, digest input, CLI path, and self-test fixture consistently.
- Check that secret handling still reports pattern names without returning matched values, and that new evidence paths cannot escape the supplied root.
- Check that changes to retry logic preserve attempt caps, failed-only retry behaviour, pending-record replacement, and the distinction between findings, refusal, and degraded exit codes.
- Check that lifecycle table changes update `STATES`, `TERMINAL`, `TRANSITIONS`, the table version or digest expectations, and both lifecycle modules’ exercises.
- Check that bus changes preserve event key completeness, sequence numbering, digest chaining, locking, and refusal before mutation when the bus is corrupt.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/lifecycle_events.py`
- `omp-plugin/scripts/lifecycle_fsm.py`
