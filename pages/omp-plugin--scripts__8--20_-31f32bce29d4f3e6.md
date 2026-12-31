<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/20)","sourcesHash":"228b9892b57555b07148cb26f63e347f5d72ae66e8ba51a279a6fbe385e84734","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py","omp-plugin/scripts/issue_sync.py"]} -->
# omp-plugin/scripts (8/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides persisted human-in-the-loop queues, pure sync and merge-gate evaluation, Linear-to-Notion issue synchronisation, and skill installation for `omp-plugin`.

## Interface (exported names and what calls them)

`omp-plugin/scripts/hitl_queue.py` exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, `resume`, `HitlError`, and exit constants; `main` dispatches CLI commands `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, and `--self-test` to them. `omp-plugin/scripts/integration_gate.py` exports `canonical_json`, `payload_digest`, `validate_payload`, `validate_sync_map`, `project`/`project_planning`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; `main` dispatches `project`, `hitl-validate`, and `merge-gate`. `omp-plugin/scripts/issue_sync.py` exports `correlation_token`, `sync_status`, `validate_managed`, `validate_items`, `load_state`, `save_state`, `sync`, `status`, `dry_run`, `SyncError`, `RateLimited`, `Unavailable`, and the `IssueClient` protocol; `main` dispatches `sync`, `status`, and `--self-test`. `omp-plugin/scripts/install.sh` is executed directly and links the skill, optionally initialises submodules, and optionally installs Python dependencies.

## Contracts (invariants and failure behaviour the code enforces)

In `omp-plugin/scripts/hitl_queue.py`, question keys are the first 16 hex characters of SHA-256 over scope, whitespace-normalised statement, and sorted option keys. Validation rejects unknown fields, invalid scopes, oversized text, fewer than two or more than eight options, duplicate option keys, and recommendations outside those keys. `enqueue_batch` validates all questions before appending any. Appends, answers, and pauses read state while holding `fsio.locked` on `queue.lock`. Answers accept only sources `human` or `substrate-precedent`; repeating the same option succeeds idempotently, changing it returns exit 1. `pause` requires open questions; `resume` returns exit 3 while any recorded pending key lacks an answer. Malformed queue JSON raises `HitlError`, mapped by `main` to exit 2.

In `omp-plugin/scripts/integration_gate.py`, payload and sync-map validation enforce exact field sets and format rules; secret-scan hits suppress the projected payload. HITL records recompute evidence and record digests, require evidence paths under the supplied root, reject stale files, and treat conflicting answers to answered records as `already_answered_conflict`. Merge evaluation blocks on SHA mismatches, missing or unsuccessful required checks, Muse score other than 5/5, unarmed status, missing evidence, rubric failures or waivers, rerun counts above two, and intent other than `land`.

In `omp-plugin/scripts/issue_sync.py`, payload keys outside the Linear or Notion allowlists raise `SyncError` before client calls. Existing state IDs are reused, otherwise correlation tokens are looked up before creation. Only `RateLimited` and `Unavailable` are retried, with capped exponential backoff; exhausted retries create pending records, processing continues, and `sync` returns exit 3. Invalid items return exit 1 before writes or client calls.

`omp-plugin/scripts/install.sh` exits 1 when the destination exists and is not a symlink; submodule and dependency failures print warnings and allow the script to continue.

## Connections (what it depends on)

`omp-plugin/scripts/hitl_queue.py` depends on sibling `fsio` and dynamically loaded `phase_graph.py` for locked JSONL access, reads and writes `<​root>/.gsd/_hitl/queue.jsonl`, and optionally calls dynamically imported `substrate_precedent` for decisions, mirroring, and application records; mirror and precedent failures are caught and do not change enqueue or answer results except that failed precedent recording prevents precedent-based answering. `omp-plugin/scripts/integration_gate.py` reads `.planning/ROADMAP.md`, `.planning/STATE.md`, sync maps, and evidence files, dynamically loads `_SECRET_PATTERNS` from sibling `quality_gate.py`, and delegates all sync execution to an injected `apply_fn`. `omp-plugin/scripts/issue_sync.py` persists `<​root>/.gsd/_issuesync/state.json` through `fsio.atomic_write_json` and calls injected Linear and Notion clients loaded from a file defining `make_clients(root)`. `omp-plugin/scripts/install.sh` depends on the repository layout, `$HOME/.agents/skills`, Git submodules, and `requirements.txt`.

## Review notes (what to check when it changes)

Check key derivation, validation limits, exit-code mapping, and lock scope in `omp-plugin/scripts/hitl_queue.py`, because they affect deduplication, answer immutability, and concurrent appends; also inspect exception swallowing around precedent and mirror calls. In `omp-plugin/scripts/integration_gate.py`, check digest inputs, evidence containment, secret-pattern loading, retry budgets, and every merge-gate blocker. In `omp-plugin/scripts/issue_sync.py`, check allowlists, adopt-before-create ordering, retry classification, per-entity state saves, and pending-record replacement. In `omp-plugin/scripts/install.sh`, check symlink replacement, externally managed Python detection, reuse of an existing `.venv`, and which failures remain non-fatal.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
- `omp-plugin/scripts/issue_sync.py`
