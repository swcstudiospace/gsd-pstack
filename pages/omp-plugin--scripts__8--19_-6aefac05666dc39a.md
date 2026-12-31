<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/19)","sourcesHash":"228b9892b57555b07148cb26f63e347f5d72ae66e8ba51a279a6fbe385e84734","sourceSha":"86dbff615b36c6489c6da997a056999f7d01cd0e","sources":["omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py"]} -->
# omp-plugin/scripts (8/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` implements persisted human-in-the-loop queues, pure sync and merge-gate evaluation, Linear-to-Notion issue synchronisation, and installation of the `gsd-poteto` skill.

## Interface

`omp-plugin/scripts/hitl_queue.py` exports `enqueue`, `enqueue_batch`, `answer_question`, `list_questions`, `pause`, `resume`, `queue_state`, `load_records`, `validate_question`, `question_key`, `open_questions`, and `main`; its CLI provides `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, and `--self-test`.

`omp-plugin/scripts/integration_gate.py` exports `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `run_sync_attempts`, `select_retry_entities`, `mint_hitl_record`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, `evaluate_merge_gate`/`merge_gate`, and `main`; its CLI provides `project`, `hitl-validate`, `merge-gate`, and `--self-test`.

`omp-plugin/scripts/issue_sync.py` exports `sync`, `dry_run`, `status`, `validate_items`, `validate_managed`, `correlation_token`, `sync_status`, `load_state`, `save_state`, `blank_state`, and `main`; its CLI provides `sync`, `status`, and `--self-test`, with clients supplied via a file defining `make_clients(root)`.

`omp-plugin/scripts/install.sh` has no exported API; executing it links `skills/gsd-poteto` into `$HOME/.agents/skills/gsd-poteto` and optionally installs Python dependencies.

## Contracts

`omp-plugin/scripts/hitl_queue.py` stores append-only JSON lines at `<​root>/.gsd/_hitl/queue.jsonl`. `question_key` hashes scope, whitespace-normalised statement, and sorted option keys. `enqueue` returns `deduped` without appending when the key exists. `enqueue_batch` validates all questions before appending. `answer_question` accepts only sources `human` and `substrate-precedent`; a repeated same option is idempotent, a different option returns `already_answered_conflict`. `pause` appends sorted open keys only when at least one exists; `resume` returns exit `3` while any paused key is unanswered. Malformed non-empty queue lines raise `HitlError`, mapped by `main` to exit `2`. Exit codes are `0`, `1` for findings/conflicts, `2` for usage/store errors, and `3` for blocked resume.

`omp-plugin/scripts/integration_gate.py` returns refusal payloads instead of writing. `validate_payload` enforces exactly `PAYLOAD_FIELDS`, status, identifier, and Notion level/step rules, and adds secret-pattern findings. `project` sets `payload` to `None` on a secret hit and reports only the pattern name. `plan_entity` performs no create for missing or duplicate live rows. `validate_hitl_answer` preserves the original record, returns a deep-copied answered record, treats a repeated option as `idempotent_noop`, and rejects conflicts, invalid options, and stale evidence. `evaluate_merge_gate` requires both required checks and the Muse record to match the exact head SHA, Muse score `5/5` with `armed` true, rubric `P1`–`P5` present with `P4` allowed `pending_post_merge`, `intent` equal to `land`, and reruns at most `2` per context.

`omp-plugin/scripts/issue_sync.py` validates items before any client call or write. Payload keys outside `LINEAR_MANAGED_FIELDS` or `NOTION_MANAGED_FIELDS` raise `SyncError`. Before creating, `sync` reuses state ids or looks up the correlation token. `RateLimited` and `Unavailable` are retried up to `max_tries` (clamped to `1..10`) with backoff capped at `8.0` seconds; exhausted failures append pending records and processing continues. It returns exit `3` when pending records remain, `1` for findings, `2` for usage/IO errors via `main`, and `0` otherwise. State is saved after each entity via `fsio.atomic_write_json`.

`omp-plugin/scripts/install.sh` runs with `set -euo pipefail`. If the destination exists and is not a symlink, it exits `1` without replacing it; otherwise `ln -sfn` replaces the link. Submodule initialisation and dependency installation warn and continue on failure.

## Connections

`omp-plugin/scripts/hitl_queue.py` imports sibling `fsio` for `locked` and `atomic_write_json`, loads sibling `phase_graph.py` for `read_jsonl` and `append_jsonl`, and optionally imports `substrate_precedent`; absence or exceptions from that module disable precedent handling and bus mirroring. Mirror updates write `.gsd/_hitl/substrate-mirror.json` best-effort under a separate lock.

`omp-plugin/scripts/integration_gate.py` loads `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder` from sibling `quality_gate.py` by file location. `project` reads `.planning/ROADMAP.md`, optional `.planning/STATE.md`, and optional `.planning/run-ledger/sync-map.json`. `validate_hitl_record` and `validate_hitl_answer` read evidence files under the supplied root to recompute SHA-256 digests.

`omp-plugin/scripts/issue_sync.py` imports sibling `fsio` and requires injected clients with `lookup`, `create`, `update`, and `read`; it contains no client construction except loading the `--client` module.

`omp-plugin/scripts/install.sh` uses `git submodule update` when `.gitmodules` exists, and `python3 -m pip install --require-hashes` against `requirements.txt`, creating `<​repo>/.venv` when the system Python has an `EXTERNALLY-MANAGED` marker and is not already in a venv.

## Review notes

Check changes to key derivation, validation limits, and record shapes in `omp-plugin/scripts/hitl_queue.py` against existing `queue.jsonl` data, since `queue_state` keeps the first question and first answer per key. Verify lock scope still wraps every check-then-append, and that precedent auto-answers still require a `recorded` application record before `answer_question` is called with `substrate-precedent`. In `omp-plugin/scripts/integration_gate.py`, check that secret hits never emit payloads or secret values, that digests are recomputed from normalised evidence, and that no code path adds transport imports, which `_self_test` asserts by AST scan. In `omp-plugin/scripts/issue_sync.py`, check allowlists, adopt-before-create ordering, retry bounds, pending-record deduplication by target and entity, and per-entity state saves. In `omp-plugin/scripts/install.sh`, check symlink replacement, non-link refusal, venv selection, and fail-soft branches.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
