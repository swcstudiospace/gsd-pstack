<!-- openwiki:v1 {"module":"omp-plugin/scripts (7/18)","sourcesHash":"2a22df471ffca8ee26383ced02564e875c290395190bc10b6b6ad085061327ad","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (7/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts are standalone command-line utilities for building import graphs, handoff and drift reports, a persisted HITL question queue, merge-gate evaluation, and local installation.

## Interface

- `omp-plugin/scripts/graphify_lite.py`: exports `module_id_for`, `build_graph`, `load_graph`, `query_graph`, `diff_graphs`, and `main`; CLI subcommands are `build`, `query` (alias `status`), and `diff`, plus `--self-test`.
- `omp-plugin/scripts/handoff_packet.py`: exports `extract_sections`, `build_packet`, and `main`; CLI accepts a positional root or `--root`/`--repo`, `--phase N`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py`: exports `inventory`, `build_diff`, and `main`; CLI accepts `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`.
- `omp-plugin/scripts/hitl_queue.py`: exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, `resume`, and `main`; CLI subcommands are `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, and `state`.
- `omp-plugin/scripts/integration_gate.py`: exports `project`/`project_planning`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `run_sync_attempts`, `mint_hitl_record`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, `evaluate_merge_gate`/`merge_gate`, and `main`; CLI subcommands are `project`, `hitl-validate`, and `merge-gate`.
- `omp-plugin/scripts/install.sh`: Bash entry point with no exported functions; it links the `gsd-poteto` skill and optionally installs Python dependencies.

## Contracts

- `omp-plugin/scripts/graphify_lite.py` emits sorted, de-duplicated module nodes and `imports` edges, marks unresolved imports as external nodes, keeps a module node for unparsable files, and omits an external edge whose id collides with an internal module. `diff` exits 0 for identical graphs and 1 for differences; other errors exit 2.
- `omp-plugin/scripts/handoff_packet.py` copies extracted markdown items without synthesis, de-duplicates list sections in order, appends structural and `missing section: <​name>` entries to `blockers`, and exits 0, 1, or 2 for complete, incomplete, or usage-error outcomes.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` files under `skills/` and regular files under `agents/`, compares SHA-256 hashes, returns sorted `only_in_source`, `only_in_mirror`, and `changed` lists, and exits 0 for a completed diff.
- `omp-plugin/scripts/hitl_queue.py` validates question shape and scope, derives 16-hex keys from scope, normalized statement, and sorted option keys, de-duplicates enqueues, validates batches before appending, rejects conflicting answers, and uses exits 0–3 for success, findings, usage/corruption, and blocked resume.
- `omp-plugin/scripts/integration_gate.py` enforces exact payload and sync-map key sets, refuses secret-bearing payloads without emitting them, re-digests HITL evidence, treats a different answer to an answered record as `already_answered_conflict`, and requires exact head-SHA binding, armed 5/5 Muse evidence, rubric passes, `intent:"land"`, and per-context reruns ≤2 for merge eligibility. CLI exits are 0, 1, or 2.
- `omp-plugin/scripts/install.sh` runs under `set -euo pipefail`, replaces an existing symlink with `ln -sfn`, exits 1 when the destination exists and is not a link, and warns and continues after submodule, venv, or pip failures.

## Connections

- All Python scripts use the standard library; `omp-plugin/scripts/hitl_queue.py` also inserts its own directory into `sys.path`, imports `fsio`, dynamically loads sibling `phase_graph.py`, and optionally imports `substrate_precedent`.
- `omp-plugin/scripts/integration_gate.py` loads secret patterns from sibling `quality_gate.py` and reads `.planning/ROADMAP.md`, `.planning/STATE.md`, evidence files, and an optional sync-map.
- `omp-plugin/scripts/handoff_packet.py` reads `.planning/STATE.md` and numbered directories under `.planning/phases/`.
- `omp-plugin/scripts/harness_drift.py` defaults to `plugins/pstack` versus `plugins/harness/pstack/claude-code` under `--repo`.
- `omp-plugin/scripts/install.sh` depends on `$HOME/.agents/skills`, the repository's `skills/gsd-poteto`, optional `.gitmodules`, and optional `requirements.txt` with `python3`, `pip`, and possibly `.venv`.

## Review notes

- Check deterministic ordering, duplicate handling, and exit codes after changing graph, packet, drift, or queue serialization.
- Check relative-import resolution, external-node collision handling, and unparsable-file handling in `omp-plugin/scripts/graphify_lite.py`.
- Check heading classification, table-row skipping, phase-directory ordering, and missing-section ordering in `omp-plugin/scripts/handoff_packet.py`.
- Check lock scope, batch atomicity, answer immutability, truncated-line handling, and precedent/mirror failures not changing queue results in `omp-plugin/scripts/hitl_queue.py`.
- Check sync-map strictness, secret-pattern loading, evidence path containment and re-digesting, retry budgets, and SHA/rubric blockers in `omp-plugin/scripts/integration_gate.py`.
- Check symlink replacement, non-link refusal, and fail-soft submodule/dependency paths in `omp-plugin/scripts/install.sh`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
