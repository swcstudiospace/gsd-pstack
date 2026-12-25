<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/16)","sourcesHash":"5926b140cd358a6fa347f913c3a7761aab979a5acbb5bbe50a2715e660954aa1","sourceSha":"9b5d54517638c9c89113af15b22ce2d338cff96f","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (5/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone command-line utilities for import graphs, handoff packets, harness drift, human-in-the-loop queues, installation, and integration-gate evaluation.

## Interface

- `omp-plugin/scripts/graphify_lite.py` exports `module_id_for`, `build_graph`, `load_graph`, `query_graph`, and `diff_graphs`; its CLI provides `build`, `query` (alias `status`), `diff`, and `--self-test`.
- `omp-plugin/scripts/handoff_packet.py` exports `extract_sections` and `build_packet`; its CLI accepts a positional root, `--root`, `--repo`, `--phase`, `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/harness_drift.py` exports `inventory` and `build_diff`; its CLI accepts `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, and `--self-test`.
- `omp-plugin/scripts/hitl_queue.py` exports `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `open_questions`, `list_questions`, `pause`, and `resume`; its CLI provides `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, and `--self-test`.
- `omp-plugin/scripts/install.sh` links the `gsd-poteto` skill into `$HOME/.agents/skills/` and optionally installs Python dependencies.
- `omp-plugin/scripts/integration_gate.py` exports payload, sync-map, projection, sync-planning, HITL-record, and merge-gate functions, including `project`/`project_planning`, `plan_entity`/`plan_sync_entity`, `validate_hitl_answer`/`validate_answer`, and `evaluate_merge_gate`/`merge_gate`; its CLI provides `project`, `hitl-validate`, `merge-gate`, and `--self-test`.

Within the given sources, other callers are the files’ own `main` functions and subprocess invocations in their self-tests.

## Contracts

- `omp-plugin/scripts/graphify_lite.py` sorts discovered files, nodes, and edges, de-duplicates module ids and edges, skips hidden paths and `__pycache__`, emits external nodes with `path: null`, and omits an external resolution whose id collides with an internal module. Files that fail to read or parse contribute a node but no edges. CLI errors print JSON to stderr and return `2`; `diff` returns `1` only when node or edge sets differ.
- `omp-plugin/scripts/handoff_packet.py` copies mapped section lines after stripping bullet, checkbox, and whitespace markers; skips table rows and headings; preserves first-seen order while de-duplicating list sections; and reports missing sections and structural problems in `blockers`. It returns `0` for a complete packet, `1` for an incomplete packet, and `2` for a missing root or invalid phase.
- `omp-plugin/scripts/harness_drift.py` inventories only `SKILL.md` files under `skills` and regular files under `agents`, compares SHA-256 hashes, and always returns `0` from its diff CLI path.
- `omp-plugin/scripts/hitl_queue.py` derives question keys from scope, whitespace-normalized statement, and sorted option keys. Validation enforces field sets, formats, lengths, option counts, and recommended-option membership. Enqueue de-duplicates by key, batch validation precedes appends, same-option answers are idempotent, different-option answers are refused, and malformed queue records raise `HitlError`. CLI outcomes use `0`, `1`, `2`, and `3` for success, findings, usage/store errors, and blocked resume.
- `omp-plugin/scripts/install.sh` runs with `set -euo pipefail`, replaces an existing destination symlink with `ln -sfn`, and exits `1` when the destination exists but is not a symlink. Submodule, virtualenv, and dependency-install failures print warnings and allow the script to continue.
- `omp-plugin/scripts/integration_gate.py` canonicalizes JSON with sorted keys for digests, strictly validates payload and sync-map key sets, recomputes HITL evidence digests and record ids, and refuses secret-bearing projection payloads by setting the payload to `None`. Merge-gate eligibility requires the specified checks, Muse score and arming fields, rubric rules, rerun limits, SHA equality, and `intent: "land"`. Its CLI returns `0`, `1`, or `2` according to each subcommand’s success, refusal, or input/IO failure handling.

## Connections

Most Python tools use only the standard library. `omp-plugin/scripts/hitl_queue.py` imports sibling `fsio`, dynamically loads sibling `phase_graph.py`, and optionally imports `substrate_precedent`. `omp-plugin/scripts/integration_gate.py` dynamically loads sibling `quality_gate.py` for secret patterns. The other tools read `.planning` content, Python source trees, skill/agent trees, graph JSON, or queue JSON under paths supplied by their callers. `omp-plugin/scripts/install.sh` invokes `git`, `python3`, virtualenv support, and pip when the corresponding files and commands are available.

## Review notes

Check changes to sorting, de-duplication, module-id derivation, relative-import resolution, and external-collision handling in `omp-plugin/scripts/graphify_lite.py` for graph determinism. Check heading classification, source ordering, and missing-section logic in `omp-plugin/scripts/handoff_packet.py`. Check inventory scope and path normalization in `omp-plugin/scripts/harness_drift.py`. Check locking, batch atomicity, answer conflicts, mirror/precedent exception paths, and exit codes in `omp-plugin/scripts/hitl_queue.py`. Check symlink replacement and failure-continuation paths in `omp-plugin/scripts/install.sh`. Check evidence-path containment, digest recomputation, secret-pattern loading, retry bounds, and SHA/rubric binding in `omp-plugin/scripts/integration_gate.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
