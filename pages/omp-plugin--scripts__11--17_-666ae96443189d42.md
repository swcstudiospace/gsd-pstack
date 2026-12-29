<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/17)","sourcesHash":"d5c7beffdfcdf7229fefe54a9f34c4ab0696a0688c2d9e7885e412fad845d23d","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/progress_report.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (11/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

Standalone Python command-line tools and state helpers for planning progress, documentation consistency, quality checks, milestone loops, run-record migration, and review-evidence scoring under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/progress_report.py`: exports `parse_roadmap`, `parse_state_phase_headings`, `parse_state_blocker_bullets`, and `compute_report(root)`; `main` accepts `--root` and `--self-test`.
- `omp-plugin/scripts/pstack_docs_check.py`: exports `check_docs(root)`; `main` accepts `--root` and `--self-test`.
- `omp-plugin/scripts/quality_gate.py`: exports `tracked_files`, `check_yaml`, `check_secrets`, `check_links`, and `self_test`; `main` dispatches `yaml`, `secrets`, or `links`, with `--root` and `--self-test`.
- `omp-plugin/scripts/ralph_milestone.py`: exports `state_path`, `plan_hash_for`, `resume_key_for`, `save_state`, `load_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, `status_state`, `self_test`, `build_parser`, and `main` with `init`, `step`, `complete`, and `status` subcommands.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main` with `run` and `--self-test`.
- `omp-plugin/scripts/record_migrations.py`: exports `MIGRATIONS`, `record_version`, `migrate_record`, `store_counts`, `migrate_store`, and `self_test`; `main` accepts `--self-test`, `--version`, `--counts`, and `--migrate` with `--store`, `--to`, `--out`, and `--receipt`.
- `omp-plugin/scripts/review_gate.py`: exports `ITEM_IDS`, `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, `run`, and `main` with `--body`, `--summary`, `--checks-json`, `--required`, `--live-pr`, `--repo`, and `--self-test`.

## Contracts

`progress_report.py` returns sorted `blockers`, `completed`, `in_progress`, and `next`; missing `ROADMAP.md` or `STATE.md`, blocker-section bullets, orphan phase directories, completed phases without directories, and stale unchecked phases become blockers, with exit 1 when any exist and 2 for missing or nonexistent roots.

`pstack_docs_check.py` returns findings sorted by `(id, path, detail)` with counts by id; dangling links or anchors, unknown or renamed slash commands, count mismatches, unknown agents or models, and README omissions produce exit 1, while usage errors produce exit 2.

`quality_gate.py` exits 0 with no violations, 1 with violations, and 2 for usage or I/O errors; secret violations contain only file, line, and pattern name, markdown checks reject absolute and outside-repository links, and YAML workflow checks require `name`, `on`, and `jobs`.

`ralph_milestone.py` uses `plan_hash = sha256(milestone_id + goal)[:12]`, derives `resume_key` as `plan_hash:iteration`, exits 0 for progress, 3 for cap or stall blockage, 4 for completion, and 2 for missing or invalid state; `init_state` rejects empty milestone, goal, units, or bounds below 1.

`ralph_milestone_tool.py` raises `RalphMilestoneError` for malformed criteria, bounds, statuses, or workbook shapes; unhardened judgement criteria return `escalated_hitl` before looping, non-complete loops persist as `failed`, and completion requires the verdict path, with workbook failure returning `rework_required`.

`record_migrations.py` treats unstamped records as version 1, deep-copies during `migrate_record`, raises `ValueError` for non-integer versions or migration gaps, and `migrate_store` refuses existing, identical, or nested destinations while reporting reconciliation only when record and transition counts are unchanged.

`review_gate.py` scores 5 only when all ten checklist items are checked and supplied check evidence is green on one valid head SHA; otherwise the score is capped at 4, with exit 0 for score 5, 1 below 5, 2 for usage errors, and 3 for degraded live-PR operation.

## Connections

Most tools use only the Python standard library. `quality_gate.py` and `review_gate.py` import sibling `core_contract`; `quality_gate.py` also invokes `git` and optionally imports PyYAML. `ralph_milestone.py` imports sibling `fsio` for state writes. `ralph_milestone_tool.py` dynamically loads sibling `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` modules and reads `registry/tools.json` through the verdict gate. `review_gate.py` invokes `gh` only for live-PR paths and dynamically loads `substrate_diff_risk` and `substrate_verdicts` when routing or recording is attempted.

## Review notes

Check regex and heading changes against checklist, phase, link, anchor, and count fixtures; preserve deterministic sorting and JSON shapes; verify exit-code changes in CLI tests; keep secret-bearing values out of emitted quality-gate and review-gate output; recheck sibling loading, registry entry handling, run-record transitions, migration reversibility, destination refusals, stall and cap counters, and self-test fixtures when shared helpers or state formats change.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/progress_report.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
