<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/17)","sourcesHash":"94c6d9ecc17155d0146d47142496ccdf606f26ecf955c60e6e7fa14f87c8cdc6","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (9/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone diagnostic, statistics, manifest-validation, and selection-explanation tools for planning trees and plugin metadata.

## Interface

- `omp-plugin/scripts/planning_health.py` exposes `check_repo`, `check_planning_dir`, `parse_roadmap_phases`, `parse_state_refs`, `build_consolidation_map`, and `write_consolidation_map`; `main` provides positional, `--root`, `--repo`, `--planning`, `--write-consolidation-map`, and `--self-test` CLI modes, invoked through `__main__` and exercised as a subprocess by its self-test.
- `omp-plugin/scripts/planning_stats.py` exposes `compute_stats`, `parse_roadmap`, `parse_roadmap_phases`, `count_requirements`, and `parse_commits`; `main` requires `--root` unless `--self-test` is used and accepts an optional `--commits-file`.
- `omp-plugin/scripts/plugin_schema_check.py` exposes `validate`, `check_manifests`, `discover`, `expand_paths`, `find_schema_dir`, and `load_schemas`; `main` accepts manifest files or directories, `--root`, explicit schema overrides, and `--self-test`.
- `omp-plugin/scripts/poteto_explain.py` exposes `explain`, `workbook_decision`, `lifecycle_decision`, `selection_view`, `validate_name`, `validate_phase`, and `validate_prompt`; `main` accepts `--root`, `--phase`, `--tool`, `--require-lifecycle`, `--self-test`, and prompt tokens.

## Contracts

- `omp-plugin/scripts/planning_health.py` emits sorted JSON with `root`, `issues`, and `summary`; its issue codes are limited to `CODES`. It exits `0` without issues, `1` with issues, and `2` for usage, unreadable explicit input, or consolidation-map generation failure. Cross-checks between ROADMAP phases and phase directories are skipped when the roadmap is unparseable or the phases directory is unusable. A consolidation entry suppresses `roadmap_phase_without_dir` only when the map parses and its named owner directory or phase exists in the checked tree and any named values agree. STATE references are resolved against the planning directory and must remain under the computed containment root and exist.
- `omp-plugin/scripts/planning_stats.py` emits sorted findings and exits `0`, `1`, or `2` for success, findings, or usage/input failure. Missing requirements give zero counts without a finding, while missing ROADMAP or STATE files produce findings. Without a commits file, `git` is `null`; malformed commits payloads raise `ValueError` internally and become exit `2` through `main`.
- `omp-plugin/scripts/plugin_schema_check.py` returns per-manifest `valid` results and exits `0` only when every result is valid, `1` for invalid or missing manifests, and `2` when schemas cannot be loaded. Duplicate input paths are deduplicated; directory discovery excludes `third_party` and `.git`.
- `omp-plugin/scripts/poteto_explain.py` always sets `would_write` to an empty list and uses `runner.dispatch(..., dry_run=True)`. It exits `0` for a clean explanation, `1` for parked or inconsistent decisions, `2` for usage errors, and `3` for specified degraded lifecycle cases. Tool names, phases, and prompts are validated before explanation.

## Connections

- `omp-plugin/scripts/planning_health.py`, `omp-plugin/scripts/planning_stats.py`, and `omp-plugin/scripts/plugin_schema_check.py` use Python standard-library modules for filesystem access, JSON, regular expressions, subprocess self-tests, and temporary fixtures.
- `omp-plugin/scripts/planning_health.py` reads `ROADMAP.md`, `STATE.md`, numbered directories under `phases/`, and optionally `run-ledger/consolidation-map.json`; its generator also uses a hardcoded consolidation table and owner anchors.
- `omp-plugin/scripts/planning_stats.py` reads `ROADMAP.md`, `STATE.md`, `REQUIREMENTS.md`, phase-directory Markdown files, file modification times, and the optional commits JSON; it invokes subprocesses only in its self-test.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` from candidate schema directories and validates `plugin.json` and `marketplace.json` documents.
- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner.py` at import time, obtains `tool_registry` and `suite_route` from it, loads a registry through `tool_registry`, and optionally loads sibling `lifecycle_next.py`.

## Review notes

- Check changes to the separately defined ROADMAP, checklist, and phase-directory regexes in `omp-plugin/scripts/planning_health.py` and `omp-plugin/scripts/planning_stats.py` for divergent phase parsing.
- For `omp-plugin/scripts/planning_health.py`, test containment-root selection for repo roots, explicit planning directories, and roots that are themselves `.planning`; also test broken symlinks, unreadable directories, duplicate phase numbers, doubled slashes, bare `.planning` references, and symlink loops.
- Verify any change to `_CONSOLIDATION_TABLE`, `_CONSOLIDATION_OWNER_ANCHORS`, or consolidation-map parsing against missing, malformed, stale, and duplicate-owner cases; generation failures must remain exit `2`.
- For `omp-plugin/scripts/planning_stats.py`, check PLAN/SUMMARY filename pairing, checkbox counting, commit-date key precedence, pre-aggregated commit payloads, and behavior when directories cannot be listed.
- For `omp-plugin/scripts/plugin_schema_check.py`, remember that `validate` implements only the schema constructs handled in the code; unknown type names pass `_is_type`, and unsupported keywords have no effect unless explicitly implemented.
- For `omp-plugin/scripts/poteto_explain.py`, check exit-code precedence when findings and lifecycle degradation coincide, decimal-phase conversion for lifecycle calls, registry membership for `--tool`, and broad exception handling around lifecycle loading and selection.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/poteto_explain.py`
