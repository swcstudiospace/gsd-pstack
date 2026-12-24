<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/16)","sourcesHash":"b366f3438c1fa3cf79cf8cee4dcf7d345b3653f1aff852ad06a721ef3e43dc8e","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (10/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python command-line checkers and bounded loop state machines for documentation consistency, repository quality, run-record migration, review evidence, and milestone execution state.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs(root)` and `main()` with `--root` and `--self-test`; it returns `{"counts": {"by_id": {...}}, "findings": [...]}` where each finding has `detail`, `id`, and `path`.
- `omp-plugin/scripts/quality_gate.py` exports `tracked_files`, `check_yaml`, `check_secrets`, `check_links`, and `self_test`; `main()` dispatches the `yaml`, `secrets`, and `links` subcommands plus `--self-test` and `--root`.
- `omp-plugin/scripts/ralph_milestone.py` exports `StateError`, `state_path`, `plan_hash_for`, `resume_key_for`, `save_state`, `load_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, `status_state`, `build_parser`, and `main()` with `init`, `step`, `complete`, and `status` subcommands.
- `omp-plugin/scripts/ralph_milestone_tool.py` exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main()` with a `run` subcommand and `--self-test`.
- `omp-plugin/scripts/record_migrations.py` exports `MIGRATIONS`, `record_version`, `migrate_record`, `store_counts`, `migrate_store`, and `main()` with `--self-test`, `--version`, `--counts`, and `--migrate` requiring `--store`, `--to`, `--out`, and `--receipt`.
- `omp-plugin/scripts/review_gate.py` exports `ITEM_IDS`, `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, and `run`; `main()` accepts `--body`, `--summary`, `--checks-json`, `--required`, `--live-pr`, `--repo`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/pstack_docs_check.py` emits findings for a missing pstack tree or README, unreadable guide docs, a missing setup skill, count claims outside the accepted tree counts, renamed or unknown slash commands, dangling links or anchors, unknown `subagent_type` values, model identifiers or prose not present in the setup skill text, and skills, playbooks, or agents absent from the README; it exits 0 with no findings, 1 with findings, and 2 for usage errors.
- `omp-plugin/scripts/quality_gate.py` exits 0 when a check passes, 1 when violations are printed, and 2 for usage or I/O errors; secret violations contain only file, line, and pattern name, link checking rejects absolute targets and skips `http`, `mailto`, and fragment-only targets, and YAML workflow checking requires top-level `name`, `on`, and `jobs`.
- `omp-plugin/scripts/ralph_milestone.py` rejects empty milestone IDs, goals, or unit lists and bounds below 1 with `StateError`; `plan_hash_for` is `sha256(milestone_id + goal)[:12]`, `step_state` increments and persists the stall counter before deciding BLOCKED, and `complete_state` advances `pointer` and `iteration` while resetting `stall` to 0; it exits 0 for OK/NEXT, 3 for BLOCKED, 4 for COMPLETE, and 2 for missing or unreadable state.
- `omp-plugin/scripts/ralph_milestone_tool.py` raises `RalphMilestoneError` for malformed bounds, phase statuses, criteria, hardeners, or workbook shapes before creating a run record; judgement criteria without hardeners return `escalated_hitl` before looping, a failed workbook verdict after loop completion returns `rework_required` rather than `done`, and only the verdict-gated path transitions the record to `done`.
- `omp-plugin/scripts/record_migrations.py` treats unstamped records as version 1, rejects non-integer versions, makes `migrate_record` return a deep-copied migrated dict and raise `ValueError` naming a missing chain step, and makes `migrate_store` refuse an existing, identical, or source-nested destination while copying non-record JSON files verbatim; its receipt sets `reconciled` only when both record and transition counts are unchanged.
- `omp-plugin/scripts/review_gate.py` marks an item checked only when every occurrence is ticked, computes 5 only when all ten items are checked and supplied check evidence is green on one valid head SHA, otherwise caps the score at 4, treats only `success` as green, and exits 0 for score 5, 1 below 5, 2 for usage errors, and 3 when `--live-pr` degrades.

## Connections

- `omp-plugin/scripts/pstack_docs_check.py` reads a `pstack/` tree of skills, playbooks, agents, `README.md`, and `docs/guide/`, and looks up `cursor-team-kit/skills` under the plugins root when the pstack directory itself is passed as `--root`.
- `omp-plugin/scripts/quality_gate.py` shells out to `git ls-files`, optionally imports PyYAML, and reads tracked files under the repository root resolved through `git rev-parse`.
- `omp-plugin/scripts/ralph_milestone.py` imports the sibling `fsio` module for `atomic_write_json` and stores state at `.gsd/ralph-milestone/state.json` under the given repo.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` modules by file path, reads phase state from `.planning/phases/`, and defaults its registry to `registry/tools.json` beside the scripts' parent directory.
- `omp-plugin/scripts/record_migrations.py` operates only on filesystem directory trees of `*.json` files and a receipt path.
- `omp-plugin/scripts/review_gate.py` shells out to `gh` only when `--live-pr` is passed, dynamically loads `substrate_diff_risk` and `substrate_verdicts` siblings, and reads PR body, SUMMARY, and checks JSON files from paths given on the command line.

## Review notes

- Check regex or constant changes in `omp-plugin/scripts/pstack_docs_check.py` against count-claim, slash-command, link, anchor-slug, agent, and model matching, and check whether the collected `named` sets remain unused for findings.
- Check changes to secret patterns, placeholder handling, YAML mode selection, and link target resolution in `omp-plugin/scripts/quality_gate.py` against the self-test drills that seed each violation type.
- Check any change to iteration, stall, or cap handling in `omp-plugin/scripts/ralph_milestone.py` against the resume-key stability and BLOCKED/COMPLETE exit paths exercised by its self-test.
- Check sibling-loading, criteria hardening, and record-transition changes in `omp-plugin/scripts/ralph_milestone_tool.py` for exception-class identity, pre-loop HITL escalation, and the rule that non-gated terminal paths persist `failed`.
- Check new entries in `omp-plugin/scripts/record_migrations.py` for exact up/down inversion and for destination-refusal and source-untouched behaviour.
- Check scoring, SHA, and redaction changes in `omp-plugin/scripts/review_gate.py` against mixed-SHA, skipped-check, and degraded-`gh` paths, and check the duplicate `_record_verdicts` call in `main()` when touching verdict recording.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
