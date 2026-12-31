<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/21)","sourcesHash":"7c9ce6f26e275608c6d73676bc33be29a2d64153cfcaf290b52ebbb312435aa2","sourceSha":"a17aa30c2c13183ca80cc4ef4cfbefe4f8aad48d","sources":["omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py","omp-plugin/scripts/kill_switch.py","omp-plugin/scripts/lifecycle_events.py"]} -->
# omp-plugin/scripts (9/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide offline sync projection and merge gating, Linear-to-Notion issue mirroring, a dispatch kill switch, and a lifecycle event bus for `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/integration_gate.py`: `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`. Its CLI exposes `project`, `hitl-validate`, `merge-gate`, and `--self-test`. Aliases preserve the shorter names.
- `omp-plugin/scripts/issue_sync.py`: `sync`, `status`, `dry_run`, `validate_items`, `validate_managed`, `correlation_token`, `sync_status`, `blank_state`, `load_state`, `save_state`, plus `SyncError`, `RateLimited`, `Unavailable`, and the `IssueClient` protocol. Its CLI exposes `sync`, `status`, and `--self-test`.
- `omp-plugin/scripts/kill_switch.py`: `state_path`, `tombstone_path`, `read_state`, `set_switch`, `set_safe_mode`, and `check_dispatch`. Its CLI exposes `engage`, `release`, `safe-mode`, `check`, `status`, and `--self-test`.
- `omp-plugin/scripts/lifecycle_events.py`: `bus_path`, `read_events`, `drive_transition`, `record_checkpoint`, `events_for`, `verify_chain`, and `exercise`. Its CLI exposes `exercise`, `show`, `verify`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/integration_gate.py` validates payloads against exactly `PAYLOAD_FIELDS`, semantic statuses, `SPE-\d+` Linear IDs, `#\d+` PR refs, and Notion level/step rules. A secret-pattern hit sets the projected payload to `None`, reports only the pattern name, and marks the entity `secret_scan_hit`. `project` reads `.planning/ROADMAP.md` and optionally `STATE.md` and a sync map; unmapped entities receive no invented IDs. `plan_entity` writes nothing: zero live rows is `target_missing`, multiple rows is `duplicate_target`, equal digest is `noop_in_sync`, otherwise `update_needed` with one write counted. `run_sync_attempts` caps attempts at `MAX_ATTEMPTS` (3), retries only `partial`, `unavailable`, or non-duplicate `drift`, and converts exceptions to `unavailable`/`transport_error`. HITL records are content-addressed over question, option IDs, evidence digest, and source kind; answered records accept only the same option as an idempotent no-op, otherwise `already_answered_conflict`. Evidence paths must stay under the root and match stored SHA-256 values. `evaluate_merge_gate` requires a 40-hex head SHA, both required checks successful at that SHA, Muse score 5/5 with `armed` true and evidence, rubric P1–P5 present with P4 alone allowed `pending_post_merge`, `intent == "land"`, and per-context reruns ≤2. CLI exits are 0 success/eligible, 1 refusal/findings, 2 usage, I/O, or malformed input.
- `omp-plugin/scripts/issue_sync.py` rejects payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` before client calls, validates keys, titles ≤300 chars, status/blocked-reason pairing, and PR refs, and returns exit 1 with no writes on findings. Existing state IDs are reused; otherwise correlation-token lookup precedes create. `RateLimited`/`Unavailable` are retried up to a clamped 1–10 tries with capped exponential backoff; exhaustion appends a pending record and yields exit 3. State is version 1 under `.gsd/_issuesync/state.json`.
- `omp-plugin/scripts/kill_switch.py` stores state at `.gsd/_control/kill_switch.json` with a tombstone beside it. Absent files mean disengaged with safe mode off. Corrupt, non-object, field-missing, badly-signed, unsigned-while-keyed, or invalid-flip state returns engaged plus safe mode. When both state and tombstone are healthy, the higher `flip` counter wins; a deleted state file falls back to the tombstone. Flips write tombstone then state before attempting a receipt; receipt failure is returned as `receipt_error` after the flip lands. `check_dispatch` refuses when engaged, or when safe mode is on and the dispatch is not a dry run; key-loading failure also returns refusal. CLI exits are 0 allowed/done, 1 refused, 2 usage.
- `omp-plugin/scripts/lifecycle_events.py` appends hash-chained JSONL events where each digest covers the canonical event without its `digest` field and `prev_digest` chains to the prior digest or `GENESIS`. A corrupt bus raises `runner.GateRefused` under the lock before any run record changes. `verify_chain` recomputes digests, sequence numbers, chaining, tool identity, transition-table legality, record backing, and current-version table pins. CLI exits are 0, 1, or 2 by command outcome.

## Connections

- `omp-plugin/scripts/integration_gate.py` loads secret patterns dynamically from sibling `quality_gate.py` (`_SECRET_PATTERNS`, `_PASSWORD_RE`, `_is_placeholder`) and raises `IntegrationGateError` if that file or list is absent. It imports only standard-library modules shown in the source; callers supply sync execution through `apply_fn` and own all live reads and writes except CLI printing.
- `omp-plugin/scripts/issue_sync.py` imports sibling `fsio` for atomic state writes and receives Linear/Notion behavior through injected clients with `lookup`, `create`, `update`, and `read`; the CLI loads clients from a file defining `make_clients(root)`.
- `omp-plugin/scripts/kill_switch.py` optionally loads sibling `record_signing` for keys and sibling `audit_log` for keyed receipts, falling back to `.gsd/_control/receipts.jsonl` only when no key is configured.
- `omp-plugin/scripts/lifecycle_events.py` depends on sibling `runner` for run lookup, transition, dispatch, text cleaning, timestamps, and state-path gating, and on `lifecycle_fsm` for the transition table, version, digest, pin note, and fixture verdict.

## Review notes

- Check changes to digest inputs (`canonical_json`, `payload_digest`, evidence normalization, record-ID fields), phase parsing regexes and status derivation, secret-scan refusal paths, retry budgets, and the merge-gate blocker set.
- Check managed-field allowlists, status mapping, pending/divergence bookkeeping, per-entity `save_state` calls, and client-call ordering in `sync`.
- Check flip-counter comparison, tombstone/state publish order, signature handling including `reanchor`, lock behavior on the non-`fcntl` path, and receipt failure surfacing.
- Check that `drive_transition` reads the transition entry written by the runner rather than pre-move state, and that new event fields are included in `_canonical`/digest coverage and `verify_chain` record checks.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
- `omp-plugin/scripts/kill_switch.py`
- `omp-plugin/scripts/lifecycle_events.py`
