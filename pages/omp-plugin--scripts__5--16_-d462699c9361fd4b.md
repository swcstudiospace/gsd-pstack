<!-- openwiki:v1 {"module":"omp-plugin/scripts (5/16)","sourcesHash":"0fd30e5a69f1731bc5766510756775c348b1e74cc59d5a2dc7bfb871db42276c","sourceSha":"12a1df34f0a09c12b96e021bb9a584b724a02b7a","sources":["omp-plugin/scripts/graphify_lite.py","omp-plugin/scripts/handoff_packet.py","omp-plugin/scripts/harness_drift.py","omp-plugin/scripts/hitl_queue.py","omp-plugin/scripts/install.sh","omp-plugin/scripts/integration_gate.py"]} -->
# omp-plugin/scripts (5/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone helper scripts in `omp-plugin/scripts/` for import graphs, handoff packets, mirror drift, human-in-the-loop queues, installation, and sync/merge gating.

## Interface

- `omp-plugin/scripts/graphify_lite.py`: `module_id_for`, `build_graph`, `load_graph`, `query_graph`, `diff_graphs`, `main`. CLI `build [root] [--out]`, `query|status <​graph> [--id]`, `diff <​old> <​new>`, `--self-test`. Subcommands print JSON to stdout.
- `omp-plugin/scripts/handoff_packet.py`: `extract_sections`, `build_packet`, `main`. CLI accepts positional repo root or `--root`/`--repo`, `--phase N`, `--json`, `--dry-run`, `--self-test`; prints packet JSON to stdout.
- `omp-plugin/scripts/harness_drift.py`: `inventory`, `build_diff`, `main`. CLI `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`, `--self-test`; prints diff JSON.
- `omp-plugin/scripts/hitl_queue.py`: `question_key`, `validate_question`, `load_records`, `queue_state`, `enqueue`, `enqueue_batch`, `answer_question`, `list_questions`, `pause`, `resume`, `open_questions`, `main`. CLI subcommands `enqueue`, `batch`, `answer`, `list`, `pause`, `resume`, `state`, plus `--self-test`.
- `omp-plugin/scripts/install.sh`: Bash installer; no exported functions. Links `skills/gsd-poteto` to `$HOME/.agents/skills/gsd-poteto` and optionally installs `requirements.txt`.
- `omp-plugin/scripts/integration_gate.py`: `canonical_json`, `payload_digest`, `file_sha256`, `load_secret_patterns`, `scan_payload_secrets`, `validate_payload`, `validate_sync_map`, `load_sync_map`, `project`/`project_planning`, `detect_drift`, `plan_entity`/`plan_sync_entity`, `upsert_payload`, `select_retry_entities`, `run_sync_attempts`, `mint_hitl_record`, `find_existing_hitl`, `validate_hitl_record`, `validate_hitl_answer`/`validate_answer`, `evaluate_merge_gate`/`merge_gate`, `main`. CLI `project`, `hitl-validate`, `merge-gate`, `--self-test`.

## Contracts

- `omp-plugin/scripts/graphify_lite.py`: emits one `module` node per `.py` file, deduplicated sorted `imports` edges, sorted nodes; skips hidden paths and `__pycache__`; duplicate module ids keep first sorted file; unparsable files contribute a node and no edges; external ids colliding with internal ids produce no edge. Errors print JSON to stderr and exit 2; `diff` exits 0 if identical, 1 if different.
- `omp-plugin/scripts/handoff_packet.py`: copies mapped markdown lines verbatim after stripping bullets/checkboxes, deduplicates list sections preserving order, skips table rows; `goal` is first non-empty goal section joined by spaces. Missing sections and unreadable/missing phase sources are appended to `blockers`. Exits 0 complete, 1 incomplete, 2 for missing root or `--phase <​ 1` via argparse error.
- `omp-plugin/scripts/harness_drift.py`: inventories only `skills/**/SKILL.md` and all regular files under `agents/`, normalized to `skills/...`/`agents/...`; `changed` requires differing SHA-256. Always exits 0 for diff runs.
- `omp-plugin/scripts/hitl_queue.py`: validates question shape, scope/option regexes, lengths, 2–8 options, `recommended` membership; keys are truncated SHA-256 of scope, normalized statement, sorted option keys. `enqueue` deduplicates by key; `enqueue_batch` validates all before appending any. Answer with same option is idempotent, different option returns `already_answered_conflict`; sources other than `human`/`substrate-precedent` are refused. Exits 0, 1 findings/conflict, 2 usage/corrupt store, 3 blocked resume.
- `omp-plugin/scripts/install.sh`: runs with `set -euo pipefail`; exits 1 if destination exists and is not a symlink; otherwise replaces symlink with `ln -sfn`. Submodule and pip steps warn and continue on failure.
- `omp-plugin/scripts/integration_gate.py`: payload/sync-map validators return error-code lists; secret-pattern hits name patterns without returning matched values and cause payload refusal in `project`. `project` requires `.planning/ROADMAP.md`. HITL validation recomputes evidence digest and record id, rejects stale/unsafe evidence. `evaluate_merge_gate` requires exact head-SHA binding, required checks successful, Muse 5/5 armed with evidence, rubric rules including only P4 may be `pending_post_merge`, `intent == "land"`, and reruns ≤2 per context. CLI exits 0 eligible/valid, 1 refused/invalid, 2 usage/IO.

## Connections

- All Python scripts use stdlib only as shown by imports; several use `subprocess` only in `_self_test` to invoke the same script file.
- `omp-plugin/scripts/hitl_queue.py` inserts its directory into `sys.path`, imports `fsio` for `locked`/`atomic_write_json`, dynamically loads sibling `phase_graph.py` for `read_jsonl`/`append_jsonl`, and optionally imports `substrate_precedent` for decide/mirror/record operations, returning `off`/`None` paths when unavailable.
- `omp-plugin/scripts/integration_gate.py` dynamically loads sibling `quality_gate.py` and reuses its `_SECRET_PATTERNS`, `_PASSWORD_RE`, and `_is_placeholder`.
- `omp-plugin/scripts/install.sh` depends on `git`, `python3`/pip, `$HOME/.agents/skills/`, `../skills/gsd-poteto`, and `../../requirements.txt` when present.
- Other scripts read filesystem inputs only: `.planning/` trees, graph JSON, `plugins/pstack` and `plugins/harness/pstack/claude-code`, or `<​root>/.gsd/_hitl/queue.jsonl`.

## Review notes

- Check deterministic ordering, deduplication, and exit codes after changing traversal, canonicalization, or sorting in any script.
- Check relative-import, longest-prefix, and external-collision handling in `omp-plugin/scripts/graphify_lite.py`; heading classification and source ordering in `omp-plugin/scripts/handoff_packet.py`.
- Check lock scope, check-then-append atomicity, and precedent mirroring side effects in `omp-plugin/scripts/hitl_queue.py`, especially that best-effort mirror failures do not alter queue results.
- Check secret-pattern loading by identity, evidence path containment, SHA binding, and rubric/check enumeration in `omp-plugin/scripts/integration_gate.py`.
- Check symlink replacement, externally-managed Python detection, and fail-soft branches in `omp-plugin/scripts/install.sh`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/graphify_lite.py`
- `omp-plugin/scripts/handoff_packet.py`
- `omp-plugin/scripts/harness_drift.py`
- `omp-plugin/scripts/hitl_queue.py`
- `omp-plugin/scripts/install.sh`
- `omp-plugin/scripts/integration_gate.py`
