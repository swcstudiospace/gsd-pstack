<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/16)","sourcesHash":"c61791e87b0cec4cde6f492d4bf6f83ad5a64676e7587223b58215baea6d17f0","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (5/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts for building planning/import graphs, assembling handoffs, detecting mirrored-tree drift, persisting blocking questions, evaluating sync and merge gates, and installing the skill link.

## Interface

- `omp-plugin/scripts/graphify_lite.py` exports `module_id_for`, `build_graph`, `load_graph`, `query_graph`, and `diff_graphs`; `main` provides `build`, `query` (alias `status`), `diff`, and `--self-test`, printing JSON to stdout.
- `omp-plugin/scripts/handoff_packet.py` exports `extract_sections` and `build_packet`; `main` accepts a positional root or `--root`/`--repo`, `--phase`, `--json`, `--dry-run`, and `--self-test`, printing the packet JSON.
- `omp-plugin/scripts/harness_drift.py` exports `inventory` and `build_diff`; `main` accepts `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`.
- `omp-plugin/scripts/hitl_queue.py` exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, and `resume`; `main` dispatches `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, and `state`.
- `omp-plugin/scripts/integration_gate.py` exports `canonical_json`, `payload_digest`, `file_sha256`, `load_secret_patterns`, `scan_payload_secrets`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `project`/`project_planning`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; `main` dispatches `project`, `hitl-validate`, and `merge-gate`.
- `omp-plugin/scripts/install.sh` is an executable Bash script with no exported functions; it creates or replaces the destination symlink and prints link/dependency status.

## Contracts

- `omp-plugin/scripts/graphify_lite.py` sorts discovered files, node ids, and edges; duplicate module ids keep the first sorted file; unparsable files add a module node without edges; duplicate edges collapse; external targets colliding with an internal module id emit no edge. `build` returns exit `0`, identical `diff` returns `0`, differing `diff` returns `1`, and caught `OSError`/`ValueError` paths return `2`.
- `omp-plugin/scripts/handoff_packet.py` classifies markdown headings into `goal`, `completed`, `remaining`, `decisions`, and `blockers`, strips bullet/numbering/checkbox markers, skips table rows and headings, de-duplicates list items preserving order, and uses the first non-empty goal. Exit `0` means no structural or missing-section blockers, `1` means the packet was still emitted with blockers, and `2` covers a missing/non-directory root or invalid `--phase` through argument handling.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` under `skills` and regular files under `agents`, normalizes keys to `skills/...` or `agents/...`, compares SHA-256 for shared paths, and returns sorted `only_in_source`, `only_in_mirror`, `changed`, and `counts`; its diff path returns `0`.
- `omp-plugin/scripts/hitl_queue.py` derives question keys from scope, whitespace-normalized statement, and sorted option keys. `validate_question` enforces scope/statement/context limits, 2–8 options with exact option fields and unique keys, `recommended` membership, and boolean `blocking`. `enqueue_batch` validates all questions before appending. Answers accept only sources `human` or `substrate-precedent`; a repeated same option is idempotent, a different option yields `already_answered_conflict`. Exit codes are `0`, `1`, `2`, and `3` for success, findings/conflict, usage/store errors, and blocked resume.
- `omp-plugin/scripts/integration_gate.py` validates exact payload and sync-map key sets, status/id formats, evidence digests, and record content digests. Secret-pattern hits produce error codes and, in `project`, set `payload` to `None`. `validate_hitl_answer` returns a copied answered record, preserves the input record, treats the same answered option as an idempotent no-op, and returns `already_answered_conflict` or `stale_evidence` where applicable. `evaluate_merge_gate` accumulates blockers for SHA binding, required checks, Muse score/arming/evidence, rubric states, rerun budgets, and `intent`. The CLI returns `0`, `1`, or `2` for success/eligible, refusal/findings, and usage/IO errors.
- `omp-plugin/scripts/install.sh` runs with `set -euo pipefail`; it exits `1` when the destination exists and is not a symlink, otherwise replaces the symlink with `ln -sfn`.

## Connections

- `omp-plugin/scripts/graphify_lite.py` uses `ast` over `.py` files plus `argparse`, `json`, `tempfile`, and `subprocess` in its self-test.
- `omp-plugin/scripts/handoff_packet.py` reads `.planning/STATE.md` and numbered `.planning/phases/` markdown files relative to the chosen root.
- `omp-plugin/scripts/harness_drift.py` hashes files under the configured source and mirror roots, defaulting to `plugins/pstack` and `plugins/harness/pstack/claude-code`.
- `omp-plugin/scripts/hitl_queue.py` inserts its script directory into `sys.path`, imports sibling `fsio`, dynamically loads sibling `phase_graph.py` as `_GRAPH`, optionally imports `substrate_precedent`, and stores records under `.gsd/_hitl/queue.jsonl`.
- `omp-plugin/scripts/integration_gate.py` dynamically loads sibling `quality_gate.py` for `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder`; its sync-attempt driver calls the caller-supplied `apply_fn`.
- `omp-plugin/scripts/install.sh` links `skills/gsd-poteto` to `$HOME/.agents/skills/gsd-poteto`, optionally initializes Git submodules, and optionally installs `requirements.txt` when `python3 -m pip` is available.

## Review notes

- Check sorting, canonicalization, digest inputs, and key derivation together, because they change emitted bytes, graph diffs, question identity, evidence digests, and merge-gate results.
- Check every new exit-code path against the CLI dispatch and self-tests; several functions return payload tuples while `main` owns printing and exit translation.
- Check duplicate handling separately for module ids, graph nodes/edges, handoff list items, hitl questions, sync-map planning keys, and payload upserts.
- Check relative-import resolution, beyond-top-level underflow, external-node creation, and omitted colliding edges in `omp-plugin/scripts/graphify_lite.py`.
- Check that unreadable files, missing roots, missing phase directories, stale evidence, unsafe evidence paths, and malformed JSON still produce the coded errors and blockers shown above.
- Check dynamic sibling loading in `omp-plugin/scripts/hitl_queue.py` and `omp-plugin/scripts/integration_gate.py`, including absent optional modules and failed precedent/mirroring calls.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
