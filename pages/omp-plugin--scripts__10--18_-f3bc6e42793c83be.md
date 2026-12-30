<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/18)","sourcesHash":"eb983729119f68f080b1def71afab3c0da1a3290cdad3f9429730c84fe761ad7","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py"]} -->
# omp-plugin/scripts (10/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python tools for checking adapter, phase, planning, and plugin-manifest consistency and for persisting phase state.

## Interface

- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree(root)` returns sorted adapters and findings; `main()` exposes `--root` and `--self-test`. Within the shown source, only `main()` and `_self_test()` call it.
- `omp-plugin/scripts/phase_graph.py`: exports `PhaseGraph`, `Node`, `GraphError`, `Refused`, `read_jsonl`, `append_jsonl`, `STATES`, `EVENTS`, and `TRANSITIONS`. `PhaseGraph` provides `fold()`, `node()`, `send()`, `activate()`, `hold()`, `repropose()`, `land()`, and `begin_attempt()`. Its CLI provides `show` and `--self-test`.
- `omp-plugin/scripts/phase_loop.py`: exports `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, and `run_with_retry()`. Its CLI provides `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`.
- `omp-plugin/scripts/plan_import_check.py`: exports `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, and `check_plan()`. Its CLI requires `--plan` and accepts `--root` and `--self-test`.
- `omp-plugin/scripts/planning_health.py`: exports `parse_roadmap_phases()`, `parse_state_refs()`, `consolidation_map_path()`, `build_consolidation_map()`, `write_consolidation_map()`, `check_planning_dir()`, and `check_repo()`. Its CLI accepts a positional root, `--root`, `--repo`, `--planning`, `--write-consolidation-map`, and `--self-test`.
- `omp-plugin/scripts/planning_stats.py`: exports `parse_roadmap()`, `parse_roadmap_phases()`, `count_requirements()`, `parse_commits()`, and `compute_stats()`. Its CLI requires `--root`, optionally accepts `--commits-file`, and provides `--self-test`.
- `omp-plugin/scripts/plugin_schema_check.py`: exports `validate()`, `discover()`, `infer_kind()`, `display_path()`, `check_manifests()`, `find_schema_dir()`, `load_schemas()`, and `expand_paths()`. Its CLI accepts manifest paths or directories, `--root`, schema overrides, and `--self-test`.

## Contracts

- `omp-plugin/scripts/orchestrate_plan_check.py` accepts either a valid `contract.json` or source references to stdin, stdout, and literal exit calls. Manifest exit codes must be unique integers from 0 through 255 after de-duplication and sorting; booleans are rejected. Missing or malformed contracts produce findings. The CLI returns 0 without findings, 1 with findings, and 2 for usage errors.
- `omp-plugin/scripts/phase_graph.py` rejects graph names not matching `GRAPH_RE`. `fold()` verifies sequence, source state, and transition target for every completed line. Illegal transitions and `LAND` without non-empty evidence raise `Refused`; unreadable logs raise `GraphError`. `RESUME` returns to the recorded hold origin. `send()` checks `expect_seq` under the lock before appending.
- `omp-plugin/scripts/phase_loop.py` rejects unknown points and non-positive phases with `PhaseLoopError`. It distinguishes `no_manifest`, `not_attached`, degraded, and failure outcomes, selects the worst exit code using `_SEVERITY_RANK`, and retries only failures whose route is `retry` and whose attempt count remains below `max_attempts`.
- `omp-plugin/scripts/plan_import_check.py` upper-cases identifiers, normalizes statement text, reports an entry as conflicting when it differs from a locked decision or an earlier plan entry with the same identifier, and excludes conflicted identifiers from `accepted`. Malformed plans, missing decision sources, and decision sources yielding no identifiers produce exit 2 through `main()`.
- `omp-plugin/scripts/planning_health.py` emits only codes in `CODES`, sorts issues by code, path, and detail, and skips roadmap-directory cross-checks when the roadmap or phases directory cannot support them. State references are resolved against the planning directory and must remain inside the selected containment root. A missing, malformed, or dangling consolidation map suppresses no issues.
- `omp-plugin/scripts/planning_stats.py` reports `missing_roadmap`, `missing_state`, `roadmap_phase_without_dir`, and `phase_dir_without_roadmap_entry`. Missing requirements produce zero counts rather than findings, and an absent commits file produces `git: null`.
- `omp-plugin/scripts/plugin_schema_check.py` implements a subset of JSON Schema validation, resolves only `#/$defs/` references, reports missing files and invalid JSON as invalid results, and returns 2 when schemas cannot be loaded.

## Connections

All shown tools primarily use the Python standard library. `omp-plugin/scripts/phase_graph.py` inserts its own directory into `sys.path` and imports sibling `fsio`; `append_jsonl()` assumes its caller holds the corresponding lock. `omp-plugin/scripts/phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` by file path. `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` from a discovered schema directory. Several tools use `subprocess`, `sys.executable`, and temporary directories only in their self-tests.

## Review notes

Check deterministic ordering and duplicate handling when changing parsers or output construction. Preserve the distinction between booleans and integers in contract, phase, and schema validation. For `omp-plugin/scripts/phase_graph.py`, verify interrupted final lines, sequence checks, hold origins, and lock-protected appends together. For `omp-plugin/scripts/planning_health.py`, test broken symlinks, unreadable directories, explicit planning directories, `..` references, and consolidation maps whose targets are absent. For `omp-plugin/scripts/phase_loop.py`, verify that non-transient failures are not retried and that graph-backed attempt counting survives reloading.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
