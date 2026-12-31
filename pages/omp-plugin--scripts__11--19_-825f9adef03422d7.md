<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/19)","sourcesHash":"80e7e6f8e9092e2ee149f877fb824898665fae984def3f78ba919d4d8f92896a","sourceSha":"86dbff615b36c6489c6da997a056999f7d01cd0e","sources":["omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (11/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone Python command-line tools for checking imported plans, `.planning/` trees, plugin manifests, and `/gsd-poteto` selection decisions without a shared runtime.

## Interface

- `omp-plugin/scripts/plan_import_check.py` exports `extract_entries`, `parse_plan_json`, `load_plan`, `load_decisions`, `check_plan`, and `main`; it is invoked as a CLI with `--plan`, `--root`, or `--self-test`.
- `omp-plugin/scripts/planning_health.py` exports `parse_roadmap_phases`, `parse_state_refs`, `consolidation_map_path`, `build_consolidation_map`, `write_consolidation_map`, `check_planning_dir`, `check_repo`, and `main`; its CLI accepts a positional root, `--root`/`--repo`, `--planning`, `--write-consolidation-map`, or `--self-test`.
- `omp-plugin/scripts/planning_stats.py` exports `parse_roadmap`, `parse_roadmap_phases`, `count_requirements`, `parse_commits`, `compute_stats`, and `main`; its CLI requires `--root` unless `--self-test` is given and accepts `--commits-file`.
- `omp-plugin/scripts/plugin_schema_check.py` exports `validate`, `discover`, `infer_kind`, `display_path`, `check_manifests`, `find_schema_dir`, `load_schemas`, `expand_paths`, and `main`; its CLI takes manifest paths or directories, `--root`, schema overrides, or `--self-test`.
- `omp-plugin/scripts/poteto_explain.py` exports `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, `explain`, `dumps`, `build_parser`, and `main`; its CLI requires `--root` and a prompt unless `--self-test` is given.
- Each file's `if __name__ == "__main__"` block calls `sys.exit(main())`; embedded self-tests call library functions directly and also invoke the script through `subprocess` where shown.

## Contracts

- `omp-plugin/scripts/plan_import_check.py` upper-cases ids, normalises statement text by removing the id token, backticks, asterisks, case, whitespace runs, and edge punctuation, and reports a conflict when a plan id differs from the first locked decision with that id or from its own first plan occurrence; `accepted` and `conflicts` are sorted, and the process returns 0, 1, or 2 for clean, conflicted, or malformed/usage outcomes.
- `omp-plugin/scripts/planning_health.py` emits issues only from the closed `CODES` tuple, sorts issues by `(code, path, detail)`, returns 0/1/2, and suppresses `roadmap_phase_without_dir` only when a consolidation-map entry resolves to an existing phase directory.
- `omp-plugin/scripts/planning_stats.py` treats missing `ROADMAP.md`, missing `STATE.md`, roadmap phases without directories, and directories without roadmap entries as findings, returns 0/1/2, and sets `git` to `None` when no commits file is supplied.
- `omp-plugin/scripts/plugin_schema_check.py` deduplicates manifest paths, sorts results by displayed path, and returns 0 only when every result is valid, 1 for invalid or missing manifests, and 2 for schema/input errors caught in `main`.
- `omp-plugin/scripts/poteto_explain.py` always sets `would_write` to `[]` and `would_persist` to `False` in the selection view, validates `--tool` and `--phase` against regular expressions, and returns 1 for parked/inconsistent outcomes, 2 for usage errors, and 3 for specified lifecycle-degraded outcomes.
- Outside self-test fixtures, the only filesystem write shown is the consolidation map written by `write_consolidation_map` in `omp-plugin/scripts/planning_health.py` when `--write-consolidation-map` is used.

## Connections

- All five scripts use Python standard-library modules; none imports a third-party package in the shown code.
- `omp-plugin/scripts/plan_import_check.py` reads the plan file and `STATE.md`/`CONTEXT.md` files under the root, `.planning/`, and sorted `.planning/phases/*/` directories, with the first source winning for a repeated decision id.
- `omp-plugin/scripts/planning_health.py` reads `ROADMAP.md`, `STATE.md`, numbered directories under `phases/`, and `run-ledger/consolidation-map.json` under the planning directory.
- `omp-plugin/scripts/planning_stats.py` reads `ROADMAP.md`, `STATE.md`, `REQUIREMENTS.md`, numbered phase directories, and an optional JSON commits file.
- `omp-plugin/scripts/plugin_schema_check.py` reads `plugin.json`/`marketplace.json` manifests and schema files located through `find_schema_dir`; discovery prunes `third_party` and `.git`.
- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner.py` at import time, reuses its `tool_registry` and `suite_route`, and optionally loads sibling `lifecycle_next.py` through `importlib.util`.

## Review notes

- For `omp-plugin/scripts/plan_import_check.py`, check id extraction boundaries, the first-80-characters bullet scan, synthesised `D-<​n>` ids under decision headings, JSON entry key handling, and that conflicted ids are removed from `accepted`.
- For `omp-plugin/scripts/planning_health.py`, check containment resolution for `.planning` references, broken-symlink reporting, unreadable-directory handling, missing versus non-directory `phases/`, duplicate phase numbers, and consolidation-map failure behaviour.
- For `omp-plugin/scripts/planning_stats.py`, check `PLAN`/`SUMMARY` filename pairing, checked versus total roadmap phases, checkbox counting, commit date extraction, and timeline handling when no files exist.
- For `omp-plugin/scripts/plugin_schema_check.py`, check the implemented schema subset, `$ref` resolution only under `#/$defs/`, `oneOf` counting, type handling for booleans versus integers, and duplicate-path handling.
- For `omp-plugin/scripts/poteto_explain.py`, check that `explain` still calls `runner.dispatch(..., dry_run=True)`, that lifecycle loading failures degrade rather than raise, and that exit-code precedence keeps findings ahead of degraded handling.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/poteto_explain.py`
