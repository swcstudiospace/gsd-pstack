<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/16)","sourcesHash":"50829f4e2ef6927990385a6d9ca8ce3126db760275165fd3b7c40a01ffb2c04a","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/pstack_docs_check.py","omp-plugin/scripts/quality_gate.py","omp-plugin/scripts/ralph_milestone.py","omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py"]} -->
# omp-plugin/scripts (10/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python checkers and bounded-loop state tools for documentation consistency, repository quality gates, milestone execution, run-record migration, and review-evidence scoring.

## Interface

- `omp-plugin/scripts/pstack_docs_check.py` exports `check_docs(root)` and `main(argv)`; its CLI accepts `--root` and `--self-test`, and within the shown code only `main()` and the self-test call `check_docs`.
- `omp-plugin/scripts/quality_gate.py` exports `tracked_files(root)`, `check_yaml(root, rels)`, `check_secrets(root, rels)`, `check_links(root, rels)`, `self_test()`, and `main(argv)` with `yaml`, `secrets`, and `links` subcommands.
- `omp-plugin/scripts/ralph_milestone.py` exports `state_path`, `plan_hash_for`, `resume_key_for`, `save_state`, `load_state`, `next_unit`, `remaining_count`, `base_payload`, `blocked_payload`, `init_state`, `step_state`, `complete_state`, `status_state`, `self_test()`, `build_parser()`, and `main(argv)`.
- `omp-plugin/scripts/ralph_milestone_tool.py` declares `__all__` containing `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main`.
- `omp-plugin/scripts/record_migrations.py` exports `record_version`, `MIGRATIONS`, `migrate_record`, `store_counts`, `migrate_store`, `self_test()`, and `main(argv)` with `--version`, `--counts`, `--migrate`, and `--self-test` modes.
- `omp-plugin/scripts/review_gate.py` exposes `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `run`, and `main(argv)`; no other callers are shown in the given sources.

## Contracts

- `omp-plugin/scripts/pstack_docs_check.py` returns findings sorted by `(id, path, detail)` with `counts.by_id`; exit `0` means no findings, `1` means findings, and `2` means usage error; checks include dangling markdown links and anchors, slash commands not in pstack skills, team-kit skills, or `EXTERNAL`, `RENAMED` commands, count claims from `CLAIM_RE`, unknown `subagent_type` values, model IDs/prose not present in `skills/setup-pstack/SKILL.md`, and README inventory omissions; uppercase `.MD` suffixes count because markdown tests use `path.name.lower().endswith(".md")`.
- `omp-plugin/scripts/quality_gate.py` exits `0`, `1`, or `2` by outcome; secret violations record only `file:line` and pattern name; YAML checks use PyYAML when importable and otherwise minimal text checks; link checks skip fenced code, skip `http`/`https`/`mailto`/fragment-only links, reject absolute links, and require resolved paths to remain inside the repository and exist.
- `omp-plugin/scripts/ralph_milestone.py` computes `plan_hash` as `sha256(milestone_id + goal)[:12]`, derives `resume_key` as `plan_hash:iteration`, validates non-empty milestone ID, goal, unit list, and bounds at least `1`; `step_state` blocks with exit `3` on cap or stall, `complete_state` advances pointer and iteration and resets stall, completed work reports exit `4` via `step_state`/`complete_state` when no units remain, and missing or incomplete state raises `StateError` mapped to exit `2` in `main`.
- `omp-plugin/scripts/ralph_milestone_tool.py` raises `RalphMilestoneError` for malformed bounds, criteria, phase statuses, workbook shapes, missing siblings, or non-callable bodies; `run_milestone_tool` creates and persists a run record before looping, returns `escalated_hitl` without running the body when judgement criteria lack hardeners, returns `rework_required` when workbook/verdict gating fails after loop completion, and returns `complete` only after the verdict path transitions the record to `done`.
- `omp-plugin/scripts/record_migrations.py` treats unstamped records as version `1`, requires integer non-boolean `schema_version`, deep-copies in `migrate_record`, registers only `(1, 2)` with `_up_1_to_2` and `_down_2_to_1`, and raises `ValueError` when a migration step is missing; `migrate_store` refuses existing, identical, or source-nested destinations, copies non-object JSON verbatim, and sets `reconciled` only when before/after record and transition counts match.
- `omp-plugin/scripts/review_gate.py` classifies each of ten `ITEM_IDS` as checked, unchecked, or missing; score is `5` only when all items are checked and supplied check evidence is green on one valid head SHA, otherwise `floor(5 * checked / total)` capped at `4`; exits are `0` for score `5`, `1` below `5`, `2` for usage errors, and `3` when live PR lookup degrades.

## Connections

- `omp-plugin/scripts/ralph_milestone.py` imports sibling `fsio` by prepending its script directory to `sys.path`; `omp-plugin/scripts/review_gate.py` imports sibling `core_contract` and can lazily load `substrate_diff_risk` and `substrate_verdicts`.
- `omp-plugin/scripts/ralph_milestone_tool.py` loads sibling modules `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` from files beside itself and consults `registry/tools.json` by default; its default CLI body reads `<​repo>/.planning/phases/*/`.
- `omp-plugin/scripts/quality_gate.py` depends on `git ls-files` and `git rev-parse --show-toplevel`, optionally imports PyYAML, and excludes `gsd-core/` and `plugins/` tracked paths from its repository scan.
- `omp-plugin/scripts/pstack_docs_check.py` depends only on files under the resolved pstack tree plus `cursor-team-kit/skills` under the derived plugins root.
- `omp-plugin/scripts/review_gate.py` shells out to `gh` only through explicit live-PR code paths shown via `_gh_json`.
- `omp-plugin/scripts/record_migrations.py` depends only on directories of `*.json` files given as source, destination, and receipt paths.

## Review notes

- Check changes to regular expressions, inventories, and sorting in `omp-plugin/scripts/pstack_docs_check.py` against finding IDs, paths, details, and exit codes, not only against clean fixtures.
- Check `omp-plugin/scripts/quality_gate.py` changes for scope changes in `SUBMODULE_ROOTS`, `SECRET_SCOPE_DIRS`, YAML mode selection, fence blanking, and reference-definition link handling.
- Check `omp-plugin/scripts/ralph_milestone.py` changes for pointer, iteration, stall, cap, and `resume_key` transitions across `init`, repeated `step`, `complete`, recovery, and exhaustion.
- Check `omp-plugin/scripts/ralph_milestone_tool.py` changes for sibling loading, exception-class identity reuse, record creation before work, pre-loop HITL escalation, and every non-`done` terminal path.
- Check `omp-plugin/scripts/record_migrations.py` changes for new `MIGRATIONS` steps in both directions, destination refusal rules, verbatim copying, and receipt counts.
- Check `omp-plugin/scripts/review_gate.py` changes for checkbox classification across multiple sources, single-SHA green-check logic, degraded live-PR behaviour, diff-risk tightening, and redaction in both stdout and stderr paths.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/pstack_docs_check.py`
- `omp-plugin/scripts/quality_gate.py`
- `omp-plugin/scripts/ralph_milestone.py`
- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
