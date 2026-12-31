<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/20)","sourcesHash":"eda9409f070b10f67f3c750ce0f4de440cf26fec19f4a378e5665c57dc0b793d","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/phase_snapshot.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (11/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python command-line tools for phase-loop dispatch, state snapshots, plan and planning-tree checks, plugin-manifest validation, and read-only selection explanation.

## Interface

- `omp-plugin/scripts/phase_loop.py` exports `dispatch_point`, `dispatch_phase`, `step_report`, `classify_worker_failure`, `route_worker_failure`, and `run_with_retry`; its CLI provides `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`.
- `omp-plugin/scripts/phase_snapshot.py` exports `snapshot`, `restore`, `verify`, and `SnapshotError`; its CLI provides `snapshot`, `restore`, `verify`, and `--self-test`.
- `omp-plugin/scripts/plan_import_check.py` exports `extract_entries`, `parse_plan_json`, `load_plan`, `load_decisions`, and `check_plan`; its CLI takes `--plan`, `--root`, and `--self-test`.
- `omp-plugin/scripts/planning_health.py` exports `parse_roadmap_phases`, `parse_state_refs`, `check_planning_dir`, `check_repo`, `build_consolidation_map`, and `write_consolidation_map`; its CLI accepts a path, `--root`/`--repo`, `--planning`, `--write-consolidation-map`, and `--self-test`.
- `omp-plugin/scripts/planning_stats.py` exports `parse_roadmap`, `parse_roadmap_phases`, `count_requirements`, `parse_commits`, and `compute_stats`; its CLI takes `--root`, `--commits-file`, and `--self-test`.
- `omp-plugin/scripts/plugin_schema_check.py` exports `validate`, `discover`, `infer_kind`, `check_manifests`, `find_schema_dir`, `load_schemas`, and `expand_paths`; its CLI takes manifest paths or directories, `--root`, schema overrides, and `--self-test`.
- `omp-plugin/scripts/poteto_explain.py` exports `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, and `explain`; its CLI takes `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and prompt tokens.

## Contracts

- In `omp-plugin/scripts/phase_loop.py`, exit codes are `0`–`6`; an unknown point or non-positive/non-integer phase raises `PhaseLoopError`. No manifest returns exit `0` with `no_manifest`; no entry at a requested point returns exit `0` with `not_attached`. `_SEVERITY_RANK` makes verification failure outrank other codes. `run_with_retry` retries only failures whose route is `retry` and whose attempt count is below `max_attempts`, using `BACKOFF_SECONDS`.
- In `omp-plugin/scripts/phase_snapshot.py`, snapshot names must match `_NAME_RE`; manifest paths must be relative and contain no `..` component. Trees over `MAX_FILES` or `MAX_BYTES` are refused; symlinks found by `_tree_files` are refused. `snapshot` refuses duplicate names and source/store containment. `restore` checks stored entries against the manifest before modifying the target, refuses target/store containment, removes files absent from the manifest, then returns the result of `verify`.
- In `omp-plugin/scripts/plan_import_check.py`, IDs are upper-cased and statement comparison removes the ID token, backticks, asterisks, case, whitespace runs, and leading/trailing characters in `_STRIP_CHARS`. A differing locked decision or differing duplicate plan ID produces a conflict and removes that ID from `accepted`; output is `{accepted, conflicts}` sorted as coded.
- In `omp-plugin/scripts/planning_health.py`, issue codes are limited to `CODES`; issues are sorted by `(code, path, detail)`. Roadmap/phase-directory cross-checks are skipped when the roadmap is unparseable or the phases directory state sets `phases_unreadable`. Consolidation suppression applies only when the map entry resolves to an existing phase directory.
- In `omp-plugin/scripts/planning_stats.py`, findings are limited to `CODES`; missing `REQUIREMENTS.md` yields zero counts without a finding. `parse_commits` raises `ValueError` for payload shapes other than a list, a mapping with a commits list, or a mapping with an integer commits count.
- In `omp-plugin/scripts/plugin_schema_check.py`, `validate` handles `$ref` only under `#/$defs/`, plus `const`, `oneOf`, `type`, `minLength`, `pattern`, `uniqueItems`, `items`, `minProperties`, `required`, `properties`, and `additionalProperties`; `bool` is excluded from integer/number type checks.
- In `omp-plugin/scripts/poteto_explain.py`, tool names must match `NAME_RE`, phases must match `PHASE_RE`, and prompts must be non-empty, NUL-free, and at most `MAX_PROMPT_CHARS`. `explain` calls `runner.dispatch(..., dry_run=True)` and constructs `would_write` as `[]`.

## Connections

- `omp-plugin/scripts/phase_loop.py` loads sibling `core_contract.py` and `skill_chains.py` by file path through `_load_module`; `run_with_retry` optionally calls methods on a `PhaseGraph` object supplied by the caller.
- `omp-plugin/scripts/phase_snapshot.py`, `omp-plugin/scripts/plan_import_check.py`, `omp-plugin/scripts/planning_stats.py`, and `omp-plugin/scripts/plugin_schema_check.py` use only Python standard-library imports shown in the sources.
- `omp-plugin/scripts/planning_health.py` reads `ROADMAP.md`, `STATE.md`, `phases/`, and `run-ledger/consolidation-map.json` under a planning directory; `build_consolidation_map` uses the hardcoded `_CONSOLIDATION_TABLE` and `_CONSOLIDATION_OWNER_ANCHORS`.
- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner.py` at import time, re-exports `runner.tool_registry` and `runner.suite_route`, and optionally loads sibling `lifecycle_next.py` inside `lifecycle_decision`.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` via `find_schema_dir` and `load_schemas`.

## Review notes

- Check changes to exit-code mapping, `_SEVERITY_RANK`, early `break` in `dispatch_phase`, and retry/classification branches in `omp-plugin/scripts/phase_loop.py` against every caller of the returned codes.
- Check path validation, containment checks, pre-restore manifest verification, and empty-directory cleanup in `omp-plugin/scripts/phase_snapshot.py` when changing snapshot layout or restore order.
- Check ID extraction windows, decision-source precedence, duplicate handling, and JSON key lists in `omp-plugin/scripts/plan_import_check.py`; first occurrences and conflict removal affect `accepted`.
- Check containment-root selection in `_repo_target`, `_resolve_target`, and `check_planning_dir` in `omp-plugin/scripts/planning_health.py`, together with consolidation-map parsing, before changing CLI argument handling.
- Check roadmap/checklist regex sharing and summary-partner naming in `omp-plugin/scripts/planning_stats.py` and `omp-plugin/scripts/planning_health.py`; both parse phase numbers independently.
- Check unsupported schema keywords in `omp-plugin/scripts/plugin_schema_check.py`: constructs outside the implemented subset are not rejected by `validate` unless they affect implemented checks.
- Check degraded-lifecycle handling in `omp-plugin/scripts/poteto_explain.py`: missing `lifecycle_next.py` returns a note and degraded flag, while exit `3` depends on `require_lifecycle` and the note value.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/phase_snapshot.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/poteto_explain.py`
