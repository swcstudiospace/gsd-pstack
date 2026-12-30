<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/18)","sourcesHash":"d5c7beffdfcdf7229fefe54a9f34c4ab0696a0688c2d9e7885e412fad845d23d","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/progress_report.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (12/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python CLI scripts for progress reporting, documentation and quality checks, bounded milestone loops, run-record migration, and review-evidence verification.

## Interface

- `omp-plugin/scripts/progress_report.py` exports `parse_roadmap`, `parse_state_phase_headings`, `parse_state_blocker_bullets`, and `compute_report`; its `main` CLI requires `--root` or `--self-test` and is called only via `__main__`.
- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs`; its `main` CLI requires `--root` or accepts `--self-test`.
- `omp-plugin/scripts/quality_gate.py` exports `tracked_files`, `check_yaml`, `check_secrets`, `check_links`, and `self_test`; its `main` dispatches the `yaml`, `secrets`, and `links` subcommands.
- `omp-plugin/scripts/ralph_milestone.py` exports `StateError`, `state_path`, `plan_hash_for`, `resume_key_for`, `save_state`, `load_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, `status_state`, `self_test`, `build_parser`, and `main` with `init`/`step`/`complete`/`status` subcommands.
- `omp-plugin/scripts/ralph_milestone_tool.py` exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main` with a `run` subcommand.
- `omp-plugin/scripts/record_migrations.py` exports `record_version`, `MIGRATIONS`, `migrate_record`, `store_counts`, `migrate_store`, and `self_test`; its `main` supports `--self-test`, `--version`, `--counts`, and `--migrate` with `--store`/`--to`/`--out`/`--receipt`.
- `omp-plugin/scripts/review_gate.py` exports `ITEM_IDS`, `UsageError`, `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, `run`, and `main`.

## Contracts

- `omp-plugin/scripts/progress_report.py` returns sorted `blockers`, `completed`, and `in_progress`, plus `next` as the lowest incomplete phase with action `execute-plan`, `complete-phase`, or `plan-phase`; exit codes are 0, 1 for blockers, and 2 for usage errors.
- `omp-plugin/scripts/pstack_docs_check.py` returns findings sorted by `(id, path, detail)` with `counts.by_id`; exit codes are 0, 1 for findings, and 2 for usage errors.
- `omp-plugin/scripts/quality_gate.py` returns violation strings per check; exit codes are 0, 1 for violations, and 2 for usage or I/O errors from `main`.
- `omp-plugin/scripts/ralph_milestone.py` computes `plan_hash` as `sha256(milestone_id + goal)[:12]` and `resume_key` as `plan_hash:iteration`; `step_state` and `complete_state` return 0, 3 for `BLOCKED` on stall or cap, and 4 for `COMPLETE`, while `main` maps `StateError` to exit 2.
- `omp-plugin/scripts/ralph_milestone_tool.py` creates and transitions a run record to `running` before looping; judgement criteria without a hardener return `escalated_hitl` before any body call, a non-complete loop persists `failed`, and a workbook or verdict failure after loop completion returns `rework_required` with record state `failed`.
- `omp-plugin/scripts/record_migrations.py` treats unstamped records as version 1, deep-copies in `migrate_record`, and raises `ValueError` on a missing chain step; `migrate_store` refuses an existing, identical, or nested destination and sets `reconciled` only when record and transition counts are unchanged.
- `omp-plugin/scripts/review_gate.py` scores 5 only when all ten `ITEM_IDS` are checked and supplied check evidence is all `success` on one valid head SHA, otherwise capping at 4; exit codes are 0 for score 5, 1 below 5, 2 for usage errors, and 3 for degraded `--live-pr`.

## Connections

- `omp-plugin/scripts/progress_report.py` reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `.planning/phases/` under the given root.
- `omp-plugin/scripts/pstack_docs_check.py` reads the `pstack/` tree, `pstack/README.md`, `pstack/docs/guide/`, and `skills/setup-pstack/SKILL.md`, plus `cursor-team-kit/skills` from the plugins root.
- `omp-plugin/scripts/quality_gate.py` inserts its own directory into `sys.path`, imports `core_contract`, shells out to `git ls-files` and `git rev-parse`, and uses PyYAML when importable.
- `omp-plugin/scripts/ralph_milestone.py` inserts its own directory into `sys.path`, imports `fsio` for state writes, and stores state at `.gsd/ralph-milestone/state.json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling modules `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` by file path, reads `.planning/phases/` verification files, and defaults its registry to `registry/tools.json` beside the parent directory.
- `omp-plugin/scripts/record_migrations.py` operates only on directory trees of `*.json` files and writes the migrated destination tree and receipt file.
- `omp-plugin/scripts/review_gate.py` imports `core_contract`, reads body/summary/checks files, shells out to `gh` only for `--live-pr`, and dynamically loads `substrate_diff_risk` and `substrate_verdicts` siblings.

## Review notes

- Check regex and parsing changes in `omp-plugin/scripts/progress_report.py`, `omp-plugin/scripts/pstack_docs_check.py`, and `omp-plugin/scripts/review_gate.py` against their `_self_test`/`self_test` fixtures, since classification depends on exact heading, checklist, link, anchor, and checkbox patterns.
- Check exit-code changes in every `main`, especially where 1, 2, 3, or 4 distinguish blockers, usage errors, degradation, blocking, and completion.
- Check sibling-API changes for `omp-plugin/scripts/ralph_milestone_tool.py` and `omp-plugin/scripts/review_gate.py`, which load modules by path and verify required attributes.
- Check `MIGRATIONS` chain edits in `omp-plugin/scripts/record_migrations.py` for inverse up/down behaviour and gap errors, and check `core_contract.SECRET_PATTERNS` changes, which affect both `omp-plugin/scripts/quality_gate.py` and `omp-plugin/scripts/review_gate.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/progress_report.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
