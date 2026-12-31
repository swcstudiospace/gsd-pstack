<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/19)","sourcesHash":"b7a6834371bbe6756d2ea1057cf12cf9e1b99dc7cc1e230ada75e7debf48ebec","sourceSha":"19781bcba75c8d88b8959b0bf04c2596a078e4ce","sources":["omp-plugin/scripts/phase_snapshot.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py","omp-plugin/scripts/poteto_explain.py"]} -->
# omp-plugin/scripts (11/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python command-line tools for phase snapshots, plan and planning-tree checks, plugin manifest validation, and read-only explanation of poteto tool selection.

## Interface

- `omp-plugin/scripts/phase_snapshot.py` exports `SnapshotError`, `snapshot()`, `verify()`, `restore()`, and `main()`; `main()` dispatches the `snapshot`, `restore`, and `verify` subcommands and `--self-test`, and `restore()` calls `verify()` before returning.
- `omp-plugin/scripts/plan_import_check.py` exports `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, `check_plan()`, and `main()`; `main()` loads a plan and locked decisions, then prints the result of `check_plan()`.
- `omp-plugin/scripts/planning_health.py` exports `parse_roadmap_phases()`, `parse_state_refs()`, `consolidation_map_path()`, `build_consolidation_map()`, `write_consolidation_map()`, `check_planning_dir()`, `check_repo()`, and `main()`; `check_repo()` delegates to `check_planning_dir()`, and `main()` either calls `check_planning_dir()` or `write_consolidation_map()`.
- `omp-plugin/scripts/planning_stats.py` exports `parse_roadmap()`, `parse_roadmap_phases()`, `count_requirements()`, `parse_commits()`, `compute_stats()`, and `main()`; `main()` parses an optional commits file and prints `compute_stats()`.
- `omp-plugin/scripts/plugin_schema_check.py` exports `validate()`, `discover()`, `infer_kind()`, `check_manifests()`, `find_schema_dir()`, `load_schemas()`, `expand_paths()`, and `main()`; `main()` expands manifest paths, loads schemas, and prints `check_manifests()`.
- `omp-plugin/scripts/poteto_explain.py` exports `validate_name()`, `validate_phase()`, `validate_prompt()`, `workbook_decision()`, `selection_view()`, `lifecycle_decision()`, `explain()`, `dumps()`, `build_parser()`, and `main()`; `main()` validates arguments and prints `explain()`.

## Contracts

- In `omp-plugin/scripts/phase_snapshot.py`, `_check_name()` accepts only the shown name pattern and rejects `.`/`..` forms, `_check_rel()` rejects absolute and `..` manifest paths, `_tree_files()` raises `SnapshotError` on symlinks, and `_manifest_for()` enforces `MAX_FILES = 10_000` and `MAX_BYTES = 512 * 1024 * 1024`. `snapshot()` refuses an existing destination and source/store containment in either direction, re-hashes copied files against the manifest, and removes the partial destination on `OSError`/`SnapshotError`. `restore()` hash-checks stored files and rejects symlink or escaping store entries before creating the target, deletes target files absent from the manifest, copies all manifest files, removes empty directories, and returns the result of `verify()`. CLI exit codes are `0`, `1` for refusal or non-byte-equal `restore`/`verify`, and `2` when no subcommand is given.
- In `omp-plugin/scripts/plan_import_check.py`, ids are upper-cased, `_norm_text()` removes the id token, backticks, asterisks, case differences, whitespace runs, and edge punctuation before comparison, numbered items under a decision heading receive `D-<​n>`, and the first decision source wins for duplicate ids in `load_decisions()`. `check_plan()` records a conflict for a differing duplicate plan id or a differing locked decision, removes conflicted ids from `accepted`, sorts `accepted` and `conflicts`, and the CLI returns `0`, `1`, or `2` for conflicts or malformed/usage input, with malformed-input errors printed as JSON to stderr.
- In `omp-plugin/scripts/planning_health.py`, `CODES` is the closed tuple of nine issue codes, issues are sorted by `(code, path, detail)`, and `summary.dangling_refs` counts `missing_state_ref` issues. `_consolidated_phase_numbers()` returns an empty set for a missing, unreadable, malformed, or dangling-target consolidation map, so no suppression occurs in those cases. `build_consolidation_map()` raises `ValueError` when a cited STATE anchor is absent, a mapped phase is absent from ROADMAP, or the owning directory is missing or duplicated. The CLI returns `2` for a missing explicit planning directory or consolidation-map generation failure, `1` when issues exist, and `0` otherwise.
- In `omp-plugin/scripts/planning_stats.py`, `CODES` contains `missing_roadmap`, `missing_state`, `roadmap_phase_without_dir`, and `phase_dir_without_roadmap_entry`; a missing or unreadable `REQUIREMENTS.md` yields `(0, 0)` without a finding, `git` is `None` unless `has_commits` is set, and `parse_commits()` raises `ValueError` for malformed commit payloads. The CLI returns `2` for a missing/nonexistent root or unreadable/malformed commits file, `1` when findings exist, and `0` otherwise.
- In `omp-plugin/scripts/plugin_schema_check.py`, `validate()` resolves only `#/$defs/` references, implements the shown subset of type, `const`, `oneOf`, `minLength`, `pattern`, `uniqueItems`, `items`, `required`, `properties`, `additionalProperties`, and `minProperties` checks, and contains no `format` check. Missing manifest files and invalid JSON produce `valid: False` results rather than exceptions from `_check_one()`. The CLI returns `2` on schema-loading errors, `1` unless every result is valid, and `0` when all are valid.
- In `omp-plugin/scripts/poteto_explain.py`, `validate_name()` and `validate_phase()` enforce the shown regular expressions, `validate_prompt()` rejects NUL, empty, and over-`MAX_PROMPT_CHARS` prompts, `explain()` always sets `would_write` to `[]`, and exit codes are `0`, `1` for parked/inconsistent results, `2` for usage errors, and `3` for the degraded lifecycle cases implemented in `explain()`.

## Connections

- `omp-plugin/scripts/phase_snapshot.py`, `omp-plugin/scripts/plan_import_check.py`, `omp-plugin/scripts/planning_health.py`, `omp-plugin/scripts/planning_stats.py`, and `omp-plugin/scripts/plugin_schema_check.py` import only Python standard-library modules in the shown code; `plan_import_check.py`, `planning_health.py`, `planning_stats.py`, and `plugin_schema_check.py` use `subprocess` with `sys.executable` in their self-tests.
- `omp-plugin/scripts/plan_import_check.py` reads `STATE.md`/`CONTEXT.md` at the root, under `.planning/`, and under `.planning/phases/*/`; `omp-plugin/scripts/planning_health.py` and `omp-plugin/scripts/planning_stats.py` read `.planning/ROADMAP.md`, `STATE.md`, `phases/`, and related planning files.
- `omp-plugin/scripts/planning_health.py` reads and, via `write_consolidation_map()`, writes `run-ledger/consolidation-map.json` under the planning directory, using the hard-coded `_CONSOLIDATION_TABLE` and `_CONSOLIDATION_OWNER_ANCHORS`.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` via `find_schema_dir()`/`load_schemas()` and walks manifest files with `discover()`, pruning `third_party` and `.git`.
- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode = True`, loads sibling `runner` code via `_load_sibling()`, uses `runner.dispatch(..., dry_run=True)`, `runner.tool_registry`, `runner.suite_route`, and optionally loads sibling `lifecycle_next.py` for `observe`/`select`.

## Review notes

- Check name, relpath, containment, and symlink handling in `omp-plugin/scripts/phase_snapshot.py` together: `_check_name()`, `_check_rel()`, `_tree_files()`, the store-entry loop in `restore()`, and the target/store containment checks guard every path derived from names or manifest data.
- Check any change to extraction or normalisation in `omp-plugin/scripts/plan_import_check.py` against duplicate-id handling, first-source precedence, synthesised `D-<​n>` ids, JSON key precedence in `_JSON_LIST_KEYS`/`_JSON_TEXT_KEYS`, and the sorted output shape.
- Check regex or containment changes in `omp-plugin/scripts/planning_health.py` against `_repo_target()`, `_resolve_target()`, `check_planning_dir()`, broken-symlink reporting, the `missing_phases_dir` conditions, and the fail-closed behaviour of `_consolidated_phase_numbers()`; check `_CONSOLIDATION_TABLE` changes against the STATE anchors verified in `build_consolidation_map()`.
- Check `omp-plugin/scripts/planning_stats.py` changes against the distinction between findings and progress counts, SUMMARY-partner detection in `_summary_partner()`, timeline collection, and `parse_commits()` handling of list, count, and date-string shapes.
- Check `omp-plugin/scripts/plugin_schema_check.py` changes against the implemented schema subset, `$ref` resolution, boolean-versus-integer handling in `_is_type()`, duplicate-path deduplication in `check_manifests()`, and discovery pruning.
- Check `omp-plugin/scripts/poteto_explain.py` changes against the `dry_run=True` dispatch, `would_write: []`, sibling loading by file path, phase string-to-int conversion for lifecycle calls, and the precedence among `problems`, degraded lifecycle state, and `require_lifecycle` in the exit-code calculation.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/phase_snapshot.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
- `omp-plugin/scripts/poteto_explain.py`
