<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/19)","sourcesHash":"94c6d9ecc17155d0146d47142496ccdf606f26ecf955c60e6e7fa14f87c8cdc6","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (11/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides four standalone Python CLI utilities in `omp-plugin/scripts/` for auditing `.planning/` trees, summarizing them, validating plugin manifests, and explaining prompt routing decisions.

## Interface

- `omp-plugin/scripts/planning_health.py`: `main(argv)` is the CLI entry; `check_planning_dir(planning, containment_root)`, `check_repo(repo_root)`, `parse_roadmap_phases(text)`, `parse_state_refs(text)`, `build_consolidation_map(planning)`, and `write_consolidation_map(planning)` are the main programmatic surface. `_self_test()` exercises `check_repo` and the CLI via `subprocess`.
- `omp-plugin/scripts/planning_stats.py`: `main(argv)` is the CLI entry; `compute_stats(root, commits, has_commits)`, `parse_roadmap(text)`, `parse_roadmap_phases(text)`, `count_requirements(text)`, and `parse_commits(raw)` are callable directly and used by `_self_test()`.
- `omp-plugin/scripts/plugin_schema_check.py`: `main(argv)` is the CLI entry; `validate(inst, schema, root, path)`, `check_manifests(paths, schemas, root)`, `discover(base)`, `expand_paths(raw_paths, root)`, `find_schema_dir(root)`, and `load_schemas(root, ...)` form the API.
- `omp-plugin/scripts/poteto_explain.py`: `main(argv)` and `build_parser()` form the CLI; `explain(root, registry, prompt, phase, tool, require_lifecycle)`, `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, and `lifecycle_decision` are the internal surface. It loads `runner` at import time via `_load_sibling`.

## Contracts

- `omp-plugin/scripts/planning_health.py` emits JSON `{root, issues, summary}` sorted by `(code, path, detail)`; issue codes are the closed tuple `CODES`. Exit `0` means no issues, `1` means issues, `2` means usage error or `--write-consolidation-map` generation failure. Cross-checks are skipped when `unparseable_roadmap` or a `phases` structural issue fires. Consolidation-map suppression is fail-closed: a missing, malformed, or dangling-target map suppresses nothing. STATE references that resolve outside the containment root are `missing_state_ref` even if the target exists outside it.
- `omp-plugin/scripts/planning_stats.py` emits findings only for `missing_roadmap`, `missing_state`, `roadmap_phase_without_dir`, and `phase_dir_without_roadmap_entry`; unchecked phases and unfinished plans are counts, not findings. Exit is `0`, `1`, or `2` as in the docstring; a malformed `--commits-file` payload raises `ValueError` in `parse_commits` and maps to exit `2` in `main`.
- `omp-plugin/scripts/plugin_schema_check.py` implements a subset of JSON Schema draft-07: `$ref` only to `#/$defs/`, plus `type`, `required`, `properties`, `additionalProperties`, `items`, `minLength`, `pattern`, `minProperties`, `uniqueItems`, `const`, and `oneOf`. Exit `0` means all valid, `1` any invalid or missing, `2` schema or input errors. `format` is not asserted.
- `omp-plugin/scripts/poteto_explain.py` returns one JSON object with `would_write: []`, exit `0` for a clean pick, `1` for parked or inconsistent results, `2` for usage errors, and `3` for degraded lifecycle state when required. `--tool` must match `NAME_RE` and exist in the registry; `--phase` must match `PHASE_RE`; prompts are capped at 4000 characters and must be non-empty without NUL.

## Connections

- All four scripts use only the standard library. `omp-plugin/scripts/planning_health.py` and `omp-plugin/scripts/planning_stats.py` read `ROADMAP.md`, `STATE.md`, and `phases/` under a planning directory; the stats script reads an optional `--commits-file` JSON instead of invoking git.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` via `find_schema_dir`, and `discover` prunes `third_party` and `.git` during walks.
- `omp-plugin/scripts/poteto_explain.py` depends on sibling `runner.py` for `tool_registry` and `suite_route`, optionally loads sibling `lifecycle_next.py`, and resolves the tool registry relative to `REPO_ROOT`. It sets `sys.dont_write_bytecode = True` before importing siblings.

## Review notes

- `ROADMAP_PHASE_RE` and `PHASE_DIR_RE` are duplicated between `omp-plugin/scripts/planning_health.py` and `omp-plugin/scripts/planning_stats.py`; check both when either regex changes.
- In `omp-plugin/scripts/planning_health.py`, verify any change against the containment-root rules in `check_planning_dir`, `_repo_target`, and `_resolve_target`, the broken-symlink reporting paths, and the invariant that reported issue paths exist on disk.
- In `omp-plugin/scripts/plugin_schema_check.py`, `_is_type` returns `True` for unknown type names and `_ref_target` returns `None` for non-`#/$defs/` refs; changes there affect every manifest result.
- In `omp-plugin/scripts/poteto_explain.py`, changes to exit-code precedence in `explain` and to the `_Args` adapter for `lifecycle_next.select` are load-bearing; the self-test checks that `explain` creates no files.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/poteto_explain.py`
