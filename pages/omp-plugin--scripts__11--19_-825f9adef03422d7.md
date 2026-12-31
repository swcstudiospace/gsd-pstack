<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/19)","sourcesHash":"eda9409f070b10f67f3c750ce0f4de440cf26fec19f4a378e5665c57dc0b793d","sourceSha":"a4d8c049d2c74c72896efb87c40aa615754b2cb0","sources":["omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/phase_snapshot.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (11/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone `omp-plugin/scripts` tools for phase-loop attachment dispatch, phase-boundary snapshots, plan and planning-tree checks, plugin manifest validation, and read-only selection explanation.

## Interface

- `omp-plugin/scripts/phase_loop.py` exports `dispatch_point`, `dispatch_phase`, `step_report`, `classify_worker_failure`, `route_worker_failure`, `run_with_retry`, `PhaseLoopError`, `PHASE_POINTS`, `POINT_STEP`, and `main`; CLI subcommands are `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`.
- `omp-plugin/scripts/phase_snapshot.py` exports `snapshot`, `verify`, `restore`, `SnapshotError`, and `main`; CLI subcommands are `snapshot`, `restore`, `verify`, and `--self-test`.
- `omp-plugin/scripts/plan_import_check.py` exports `extract_entries`, `parse_plan_json`, `load_plan`, `load_decisions`, `check_plan`, and `main`; CLI takes `--plan`, `--root`, `--self-test`.
- `omp-plugin/scripts/planning_health.py` exports `parse_roadmap_phases`, `parse_state_refs`, `consolidation_map_path`, `build_consolidation_map`, `write_consolidation_map`, `check_planning_dir`, `check_repo`, `CODES`, and `main`.
- `omp-plugin/scripts/planning_stats.py` exports `parse_roadmap`, `parse_roadmap_phases`, `count_requirements`, `parse_commits`, `compute_stats`, and `main`.
- `omp-plugin/scripts/plugin_schema_check.py` exports `validate`, `discover`, `infer_kind`, `display_path`, `check_manifests`, `find_schema_dir`, `load_schemas`, `expand_paths`, and `main`.
- `omp-plugin/scripts/poteto_explain.py` exports `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, `explain`, `dumps`, `self_test`, `build_parser`, and `main`.

## Contracts

- `omp-plugin/scripts/phase_loop.py` validates `point` against `PHASE_POINTS` and `phase` as a positive non-bool `int`, raising `PhaseLoopError`; missing manifest returns exit `0` with `no_manifest`, missing point entry returns exit `0` with `not_attached`, manifest load/validation findings return `1`, and `_worse` ranks exit `5` above `6,4,3,2,1,0`. `dispatch_phase` stops at the first non-zero point. `run_with_retry` retries only when the routed class is `retry` and attempts remain, sleeping `BACKOFF_SECONDS[min(attempts-1,2)]`.
- `omp-plugin/scripts/phase_snapshot.py` rejects invalid names via `_NAME_RE` and `..`, rejects symlinks in `_tree_files`, enforces `MAX_FILES = 10_000` and `MAX_BYTES = 512 * 1024 * 1024`, refuses existing snapshot names and containing source/store pairs, and on copy mismatch or `OSError` removes the partial destination. `restore` hashes every stored file before mutating the target, rejects symlink or escaping store entries, rejects containing target/store pairs, deletes non-manifest files, then returns `verify` output.
- `omp-plugin/scripts/plan_import_check.py` upper-cases ids, compares via `_norm_text`, emits sorted `{accepted, conflicts}`, discards conflicted ids from `accepted`, and maps malformed plan/root/decision inputs to exit `2`, conflicts to `1`, no conflicts to `0`.
- `omp-plugin/scripts/planning_health.py` emits only codes in `CODES`, sorts issues by `(code, path, detail)`, and skips roadmap/phase-dir cross-checks when the roadmap is unparseable or `phases/` is unreadable, not a directory, or missing under the stated conditions. Consolidation suppression requires a parseable map whose target exists in `phase_dirs`.
- `omp-plugin/scripts/planning_stats.py` emits findings only for `CODES`; missing `REQUIREMENTS.md` yields `(0,0)`. Exit is `1` if findings exist, `2` for missing root or malformed commits file.
- `omp-plugin/scripts/plugin_schema_check.py` implements only `$ref` to `#/$defs/`, `const`, `oneOf`, `type`, `minLength`, `pattern`, `uniqueItems`, `items`, `required`, `properties`, `additionalProperties`, and `minProperties`; `format` is not asserted in `validate`. Exit is `0` only when all results are valid, `1` for any invalid or missing file, `2` for schema load errors.
- `omp-plugin/scripts/poteto_explain.py` sets `would_write` to `[]`, sets `selection.would_persist` to `False`, validates `--tool` against `NAME_RE` and registry membership, `--phase` against `PHASE_RE`, and prompt against NUL, emptiness, and `MAX_PROMPT_CHARS = 4000`.

## Connections

- All seven files import only the standard library at module level. `omp-plugin/scripts/phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` via `importlib.util`, and imports `phase_graph.PhaseGraph` only under `TYPE_CHECKING`.
- `omp-plugin/scripts/phase_snapshot.py`, `omp-plugin/scripts/plan_import_check.py`, `omp-plugin/scripts/planning_stats.py`, and `omp-plugin/scripts/planning_health.py` read caller-supplied filesystem trees; `omp-plugin/scripts/planning_health.py` additionally reads or writes `run-ledger/consolidation-map.json` only in `write_consolidation_map` mode.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` via `find_schema_dir`/`load_schemas`.
- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner.py` at import, re-exports its `tool_registry` and `suite_route`, and optionally loads sibling `lifecycle_next.py` inside `lifecycle_decision`.

## Review notes

- Check exit-code changes against each `main` return path and, in `omp-plugin/scripts/phase_loop.py`, against `_SEVERITY_RANK` and `core_contract.module_outcome` mapping.
- Check path handling in `omp-plugin/scripts/phase_snapshot.py` (`_check_rel`, store-entry resolution) and `omp-plugin/scripts/planning_health.py` (remainder stripping, containment resolution) for traversal or symlink regressions.
- Check deterministic ordering: sorted JSON keys, sorted issues, findings, accepted ids, and manifest results.
- Check that `omp-plugin/scripts/poteto_explain.py` still calls `runner.dispatch(..., dry_run=True)` and never calls a lifecycle applier, and that new validators in `omp-plugin/scripts/plugin_schema_check.py` handle bool-versus-int distinctly.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/phase_snapshot.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/poteto_explain.py`
