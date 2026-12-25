<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/16)","sourcesHash":"e0b0c348aae8da12a4ea15a2c1ce5c9760b06afa723b14de209d51bee40da1f4","sourceSha":"28a30cfb6b6d3350f7fab11c39d1cebfd9da493e","sources":["omp-plugin/scripts/progress_report.py","omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (10/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python CLI scripts for progress and documentation checks, repository quality gates, bounded milestone loops, run-record migration, and review-evidence scoring.

## Interface

- `omp-plugin/scripts/progress_report.py`: `parse_roadmap`, `parse_state_phase_headings`, `parse_state_blocker_bullets`, `compute_report(root)`, and `main` with `--root` and `--self-test`; prints the report JSON to stdout.
- `omp-plugin/scripts/pstack_docs_check.py`: `check_docs(root)` and `main` with `--root` and `--self-test`; prints `{"counts": {"by_id": {...}}, "findings": [...]}`.
- `omp-plugin/scripts/quality_gate.py`: `tracked_files`, `check_yaml`, `check_secrets`, `check_links`, `self_test`, and `main` with subcommands `yaml`, `secrets`, `links`, plus `--root` and `--self-test`.
- `omp-plugin/scripts/ralph_milestone.py`: `StateError`, `state_path`, `plan_hash_for`, `resume_key_for`, `save_state`, `load_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, `status_state`, `self_test`, `build_parser`, and `main` with `init`, `step`, `complete`, `status` subcommands.
- `omp-plugin/scripts/ralph_milestone_tool.py`: exported `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main` with `run` and `--self-test`.
- `omp-plugin/scripts/record_migrations.py`: `record_version`, `MIGRATIONS`, `migrate_record`, `store_counts`, `migrate_store`, `self_test`, and `main` with `--version`, `--counts`, `--migrate`/`--store`/`--to`/`--out`/`--receipt`, and `--self-test`.
- `omp-plugin/scripts/review_gate.py`: `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, `run`, and `main` with `--body`, `--summary`, `--checks-json`, `--required`, `--live-pr`, `--repo`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/progress_report.py`: exit `0` with no blockers, `1` with blockers, `2` for usage errors; blockers include missing `ROADMAP.md`/`STATE.md`, bullets under `STATE.md` headings containing `block` or `unresolved`, phase directories without roadmap entries, completed phases without directories, and stale unchecked phases whose plans all have `SUMMARY` partners.
- `omp-plugin/scripts/pstack_docs_check.py`: exit `0` with no findings, `1` with findings, `2` for usage errors; findings are sorted by `(id, path, detail)` and cover missing trees or files, count claims, slash commands, links and anchors, `subagent_type` names, model references, and README inventory entries.
- `omp-plugin/scripts/quality_gate.py`: exit `0` when a check passes, `1` on violations, `2` on usage or I/O errors; secret violations contain only `file:line` and pattern name; link checks reject absolute and outside-repository targets.
- `omp-plugin/scripts/ralph_milestone.py`: exits `0` for ok/next, `3` for `BLOCKED`, `4` for `COMPLETE`, `2` for usage or missing state; `init_state` raises `StateError` for empty milestone, goal, or units and for `max_total` or `stall_limit` below `1`; `load_state` raises `StateError` for missing, unreadable, non-dict, or incomplete state.
- `omp-plugin/scripts/ralph_milestone_tool.py`: malformed criteria, phase statuses, workbook shapes, bounds, or bodies raise `RalphMilestoneError` before a run record is created; unhardened judgement criteria return `escalated_hitl` before looping; after creation, terminal paths persist the record, with `done` reached only through the verdict path and other terminal statuses persisted as `failed`.
- `omp-plugin/scripts/record_migrations.py`: `migrate_record` returns a new dict and raises `ValueError` for non-dict records, non-integer `schema_version`, or a missing migration step; `migrate_store` raises `ValueError` when the source is not a directory, the destination exists, equals the source, or lies inside the source, and removes a partially created destination on failure.
- `omp-plugin/scripts/review_gate.py`: exit `0` for score `5`, `1` for score below `5`, `2` for `UsageError`, `3` when `--live-pr` was requested but the live leg degraded; score `5` requires all ten items checked and, when checks are supplied, all required checks green on one head SHA.

## Connections

- `omp-plugin/scripts/ralph_milestone.py` inserts its own directory into `sys.path` and imports `fsio`; `save_state` delegates to `fsio.atomic_write_json`.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling modules `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` by file path via `_load_sibling`, reusing an already-loaded module for the same file when it provides the required attributes, and reads `registry/tools.json` through `verdict_gate`.
- `omp-plugin/scripts/review_gate.py` imports `core_contract` for `scrub` and `SECRET_PATTERNS`, optionally loads `substrate_diff_risk` and `substrate_verdicts`, and invokes `gh` only through `_gh_json` when `--live-pr` is passed.
- `omp-plugin/scripts/quality_gate.py` shells out to `git ls-files` and `git rev-parse --show-toplevel`, and imports `yaml` only when available, otherwise using its minimal workflow check.
- `omp-plugin/scripts/progress_report.py`, `omp-plugin/scripts/pstack_docs_check.py`, `omp-plugin/scripts/quality_gate.py`, `omp-plugin/scripts/ralph_milestone.py`, and `omp-plugin/scripts/ralph_milestone_tool.py` each invoke themselves via `subprocess` or direct function calls inside their `--self-test` fixtures.

## Review notes

- Check exit-code changes against each script's `main`, self-test expectations, and any caller relying on `0`/`1`/`2` (plus `3`/`4` in `omp-plugin/scripts/ralph_milestone.py` and `3` in `omp-plugin/scripts/review_gate.py`).
- Check regex or parsing changes in `omp-plugin/scripts/progress_report.py`, `omp-plugin/scripts/pstack_docs_check.py`, and `omp-plugin/scripts/review_gate.py` against headings, checklist lines, anchors, and frontmatter cases already exercised by fixtures.
- Check changes to `_SIBLING_REQUIREMENTS` or `_load_sibling` in `omp-plugin/scripts/ralph_milestone_tool.py` for exception-class identity and missing-sibling failure.
- Check `MIGRATIONS` changes in `omp-plugin/scripts/record_migrations.py` for round-trip equality and `reconciled` record and transition counts.
- Check output-shape changes: sorted keys, finding and blocker ordering, and redaction in `omp-plugin/scripts/review_gate.py` and `omp-plugin/scripts/quality_gate.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/progress_report.py`
- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
