<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/20)","sourcesHash":"28764f5fcfc05f3aab83df11f90e64480f284efeffca41621c1509216c274c71","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/hitl_cards.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (8/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides persisted human-in-the-loop questions tied to runs, pure sync and merge-gate evaluation, and installation linking for the skill.

## Interface

- `omp-plugin/scripts/hitl_cards.py`: `CardError`, `raise_card(root, runs_dir, run_id, question)`, `answer_card(root, runs_dir, run_id, key, option, *, source)`, and `verify_cards(root, runs_dir, run_id)`; its `main` CLI dispatches `raise`, `answer`, and `verify`, plus `--self-test`.
- `omp-plugin/scripts/hitl_queue.py`: `HitlError`, `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, and `resume`; its `main` CLI dispatches `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, and `state`, plus `--self-test`.
- `omp-plugin/scripts/integration_gate.py`: `canonical_json`, `payload_digest`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `project`/`project_planning`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; its `main` CLI dispatches `project`, `hitl-validate`, and `merge-gate`, plus `--self-test`.
- `omp-plugin/scripts/install.sh`: an executable Bash script with no exported functions; it links the skill directory and optionally installs Python dependencies.

## Contracts

- In `omp-plugin/scripts/hitl_cards.py`, `raise_card` forces `scope` to `run:<​run_id>`, defaults `blocking` to `True`, validates before computing the key, and checks the run record before enqueueing; an existing card with different `blocking`, `context`, or `recommended` raises `CardError`, while an existing card whose queue question is missing is re-enqueued and one whose queued statement, options, or blocking flag differs raises `CardError`. `answer_card` raises `CardError` if the named run holds no matching card, compares any existing record decision against the queue answer before returning or refusing, adopts an existing queue answer with the same option into the record, and otherwise calls `answer_question` before saving the decision. `verify_cards` returns findings for malformed cards, cards missing from the queue, queue questions for the run without record cards, decision/answer presence mismatches, and disagreements in statement, options, blocking, option, source, or `answered_at`.
- In `omp-plugin/scripts/hitl_queue.py`, `validate_question` rejects unknown keys, missing required fields, scopes not matching `SCOPE_RE`, statements over 500 characters, contexts over 2000 characters, fewer than 2 or more than 8 options, options without exactly `key`, `label`, and `consequence`, duplicate or malformed option keys, a `recommended` value outside the option keys, and non-boolean `blocking`. `question_key` is the first 16 hex characters of SHA-256 over scope, whitespace-normalized statement, and sorted option keys. `enqueue` dedupes by key, `enqueue_batch` validates all questions before appending any, `answer_question` accepts only `human` or `substrate-precedent` sources and returns a conflict for a different repeated answer, and `resume` returns blocked while any paused pending key remains unanswered. Malformed JSON lines or unknown record kinds in `load_records` raise `HitlError`.
- In `omp-plugin/scripts/integration_gate.py`, `validate_payload` requires exactly the `PAYLOAD_FIELDS` keys and validates status, identifiers, and Notion level/step combinations; `project` emits `payload: None` for a secret-scan hit, reports unmapped entities without assigning identifiers, and marks mapped entities pending. `validate_hitl_record` recomputes the evidence digest and record id and returns `evidence_digest_mismatch` or `id_mismatch` on disagreement; `validate_hitl_answer` treats the same option on an answered record as an idempotent no-op, a different option as `already_answered_conflict`, and stale evidence as a refusal. `evaluate_merge_gate` requires both required check contexts at the exact head SHA with `success`, a Muse score of 5/5 armed with evidence, rubric `P1`–`P5` present with `P4` alone allowed `pending_post_merge`, `intent: "land"`, and rerun counts no greater than 2 per context.
- In `omp-plugin/scripts/install.sh`, an existing destination that is not a symlink causes exit 1; submodule and dependency-install failures print warnings and continue.

## Connections

- `omp-plugin/scripts/hitl_cards.py` loads sibling `hitl_queue` and `run_record` modules from its own directory via `_load_sibling` and reads or writes run records only through `run_record.load_run` and `run_record.save_run`.
- `omp-plugin/scripts/hitl_queue.py` imports `fsio` for locking and atomic mirror writes, loads `phase_graph.py` for JSONL reading and appending, optionally imports `substrate_precedent`, and stores records under `<​root>/.gsd/_hitl/queue.jsonl`.
- `omp-plugin/scripts/integration_gate.py` loads `quality_gate.py` from its own directory to obtain `_SECRET_PATTERNS`, reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and an optional sync-map, and returns payloads and verdicts without itself appending to the queue.
- `omp-plugin/scripts/install.sh` depends on `$HOME/.agents/skills/`, the repository's `skills/gsd-poteto` directory, `git` submodule metadata when present, and `python3`/`pip` or a repository `.venv` when `requirements.txt` exists.

## Review notes

- Check ordering around mutations in `omp-plugin/scripts/hitl_cards.py`: record checks must precede queue writes in `raise_card` and `answer_card`, and any new crash window between enqueue and `save_run` must be handled by the existing re-enqueue or adoption paths and surfaced by `verify_cards`.
- Check that any change to `question_key`, option sorting, or statement normalization in `omp-plugin/scripts/hitl_queue.py` is applied consistently to dedupe, answers, pause, and resume, and that lock scope still covers each check-then-append.
- Check that new fields in `omp-plugin/scripts/integration_gate.py` are added to every exact-key validator and canonical digest input they affect, that secret hits still suppress the payload, and that merge-gate changes preserve exact-SHA binding for both checks and the Muse record.
- Check that `omp-plugin/scripts/install.sh` still refuses to replace a non-symlink destination and that fail-soft paths do not mask a failed link.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/hitl_cards.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
