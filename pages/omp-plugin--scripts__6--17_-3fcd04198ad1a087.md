<!-- openwiki:v1 {"module":"omp-plugin/scripts (6/17)","sourcesHash":"2a22df471ffca8ee26383ced02564e875c290395190bc10b6b6ad085061327ad","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (6/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory contains standalone CLI tools for building import graphs, assembling handoffs, comparing mirrored trees, persisting blocking questions, installing a skill link, and evaluating sync, HITL, and merge gates.

## Interface

- `omp-plugin/scripts/graphify_lite.py`: exports `module_id_for`, `build_graph`, `load_graph`, `query_graph`, and `diff_graphs`; `main` provides `build`, `query` (alias `status`), `diff`, and `--self-test`.
- `omp-plugin/scripts/handoff_packet.py`: exports `extract_sections` and `build_packet`; `main` accepts a positional root, `--root`, or `--repo`, plus `--phase`, `--json`, `--dry-run`, and `--self-test`, and prints the packet JSON.
- `omp-plugin/scripts/harness_drift.py`: exports `inventory` and `build_diff`; `main` accepts `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`.
- `omp-plugin/scripts/hitl_queue.py`: exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, and `resume`; `main` provides `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, and `--self-test`, defaulting `--root` to two parents above the script.
- `omp-plugin/scripts/install.sh`: a Bash entry point with no exported functions; it links the `gsd-poteto` skill into `${HOME}/.agents/skills/gsd-poteto`.
- `omp-plugin/scripts/integration_gate.py`: exports canonicalisation and digest helpers, `load_secret_patterns`, `scan_payload_secrets`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `project`/`project_planning`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; `main` provides `project`, `hitl-validate`, `merge-gate`, and `--self-test`.

## Contracts

- In `omp-plugin/scripts/graphify_lite.py`, `_discover` skips hidden path parts and `__pycache__`, visits files in sorted order, and duplicate module ids keep the first sorted file. Nodes are sorted by `id`, edges by `(from, to, kind)`, and duplicate edges collapse. Files that fail `ast.parse` keep a node but contribute no edges. External targets colliding with an internal module id emit no edge. `build` writes and prints the graph; errors print a JSON object to stderr and exit `2`. `diff` exits `0` when node and edge sets are identical and `1` when they differ.
- In `omp-plugin/scripts/handoff_packet.py`, sources are `STATE.md` first, then phase `*.md` files in numeric phase order and filename order. Heading classification is case-insensitive substring matching, list items have bullet, numbering, and checkbox markers stripped, table rows and headings are skipped, list sections are de-duplicated preserving order, and `goal` joins the first non-empty goal section with spaces. `blockers` is extracted blockers, then structural blockers, then `missing section: <​name>` entries. Exit is `0` when complete, `1` when structural or missing-section blockers exist, and `2` for a missing/non-directory root or invalid `--phase`.
- In `omp-plugin/scripts/harness_drift.py`, `inventory` includes only `SKILL.md` under `skills/` and regular files under `agents/`, normalising keys to `skills/...` or `agents/...`; a bare subtree directory is also accepted. `build_diff` reports sorted `only_in_source`, `only_in_mirror`, and `changed` entries carrying both SHA-256 digests; the CLI diff path returns `0`.
- In `omp-plugin/scripts/hitl_queue.py`, `question_key` is the first 16 hex chars of SHA-256 over scope, whitespace-normalised statement, and sorted option keys. `validate_question` enforces scope/option-key patterns, statement and context length limits, 2–8 options, exact option keys, a recommended key among the options, and boolean `blocking`. `enqueue_batch` validates all questions before appending. Answers accept only sources `human` and `substrate-precedent`; repeating the same option is idempotent, a different option returns a conflict finding. Exit codes are `0` OK, `1` findings/conflict, `2` usage or corrupt store, and `3` for a blocked `resume`. Malformed JSON lines or unknown record kinds raise `HitlError`.
- `omp-plugin/scripts/install.sh` runs with `set -euo pipefail`; if the destination exists and is not a symlink it prints to stderr and exits `1`, otherwise it replaces the link with `ln -sfn`. Submodule, venv, and pip failures print warnings and execution continues.
- In `omp-plugin/scripts/integration_gate.py`, payloads must contain exactly the `PAYLOAD_FIELDS` keys with validated status, id, PR, and Notion level/step combinations. A secret scan hit makes `project` emit `payload: None`, an empty title, and `error_kind: "secret_scan_hit"`. `plan_entity` creates nothing for missing or duplicate live targets, compares by digest for the in-sync case, and reports drift fields otherwise. `run_sync_attempts` caps total attempts at `MAX_ATTEMPTS` and never re-attempts in-sync or non-retryable prior results. `validate_hitl_answer` checks record schema before option membership, then evidence freshness, then answer timestamps, returning a copied record on success. `evaluate_merge_gate` requires the exact head SHA on required checks and the Muse record, score 5/5 with `armed` true and an evidence reference, rubric passes (only `P4` may be `pending_post_merge`), `intent == "land"`, and per-context reruns at most `MAX_RERUNS_PER_CONTEXT`; CLI exits are `0` eligible/valid, `1` refused/invalid, and `2` for `IntegrationGateError`.

## Connections

- `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, and `omp-plugin/scripts/harness_drift.py` import only the standard library; their self-tests invoke the script itself via `subprocess`.
- `omp-plugin/scripts/hitl_queue.py` inserts its own directory into `sys.path`, imports sibling `fsio` for `locked` and `atomic_write_json`, loads sibling `phase_graph.py` by file location for `read_jsonl`/`append_jsonl`, and optionally imports `substrate_precedent`, returning `None` or `"off"` when that import or its calls fail.
- `omp-plugin/scripts/integration_gate.py` loads sibling `quality_gate.py` by file location and reads its `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder`; it also maps the legacy `programme:muse` key to `programme:routing`.
- `omp-plugin/scripts/install.sh` depends on `git`, `python3`, `pip`, `requirements.txt` at the repository root, and `${HOME}/.agents/skills/`.

## Review notes

- Check deterministic ordering and canonicalisation whenever traversal, de-duplication, or JSON emitting changes in `omp-plugin/scripts/graphify_lite.py`, `omp-plugin/scripts/handoff_packet.py`, `omp-plugin/scripts/harness_drift.py`, or `omp-plugin/scripts/integration_gate.py`.
- Check relative-import and longest-prefix resolution in `omp-plugin/scripts/graphify_lite.py`, especially beyond-top-level imports whose external target collides with an internal module id.
- Check heading classification precedence and missing-section ordering in `omp-plugin/scripts/handoff_packet.py`, and confirm `--json` and `--dry-run` remain accepted without changing the printed packet.
- Check lock scope and the `fsio`/`phase_graph` call sites in `omp-plugin/scripts/hitl_queue.py` when changing append, answer, pause, or mirror behaviour, and confirm precedent failures still leave the queue operation proceeding.
- Check evidence path containment, digest recomputation, and id recomputation in `omp-plugin/scripts/integration_gate.py`, plus SHA binding and rerun-budget handling in `evaluate_merge_gate` and attempt accounting in `run_sync_attempts`.
- Check the non-symlink destination guard and fail-soft submodule/venv/pip branches in `omp-plugin/scripts/install.sh` before changing install order or paths.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
