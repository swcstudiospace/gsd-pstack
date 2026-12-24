<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/16)","sourcesHash":"d77f0cb04521bc93445985da71aebe0a7c38b2723ace59663e5c035be715c4e9","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py"]} -->
# omp-plugin/scripts (8/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module contains standalone checkers, statistics, and state-machine helpers for orchestrate adapters, phase execution, imported plans, and `.planning/` trees in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree(root)` returns sorted adapters and findings; CLI requires `--root` unless `--self-test` is used.
- `omp-plugin/scripts/phase_graph.py`: `PhaseGraph`, `Node`, `GraphError`, `Refused`, `read_jsonl(path)`, and `append_jsonl(path, records)`; CLI supports `show` and `--self-test`; composite callers use `activate()`, `hold()`, `repropose()`, `land()`, and `begin_attempt()`.
- `omp-plugin/scripts/phase_loop.py`: `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, and `run_with_retry()`; CLI supports `points`, `dispatch`, `dispatch-phase`, and `classify`.
- `omp-plugin/scripts/plan_import_check.py`: `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, and `check_plan()` compare a plan with locked decisions; CLI requires `--plan`.
- `omp-plugin/scripts/planning_health.py`: `parse_roadmap_phases()`, `parse_state_refs()`, `check_planning_dir()`, `check_repo()`, `build_consolidation_map()`, and `write_consolidation_map()`; CLI accepts a repo path, `--root`/`--repo`, or explicit `--planning`.
- `omp-plugin/scripts/planning_stats.py`: `parse_roadmap()`, `count_requirements()`, `parse_commits()`, and `compute_stats()`; CLI requires `--root` and optionally `--commits-file`.
- `omp-plugin/scripts/plugin_schema_check.py`: `validate()`, `discover()`, `infer_kind()`, `check_manifests()`, `load_schemas()`, and `expand_paths()` validate `plugin.json` and `marketplace.json` inputs or discovered manifests.

## Contracts

- `omp-plugin/scripts/orchestrate_plan_check.py` accepts `contract.json` only with non-empty `stdin`/`stdout` strings and a non-empty list of unique integer exit codes in `0..255`; otherwise it emits `malformed_contract`. Without a manifest it infers advertisement from source regex matches and emits missing-field findings. Adapters and findings are deterministically sorted; CLI exits `0`, `1`, or `2` for success, findings, or usage errors.
- `omp-plugin/scripts/phase_graph.py` folds JSONL transitions and raises `GraphError` when sequence, source state, or computed target disagrees. `LAND` requires a non-empty evidence reference; illegal transitions raise `Refused`. `RESUME` returns to the recorded hold origin or `active`. `send()` checks `expect_seq` under a lock before appending.
- `omp-plugin/scripts/phase_loop.py` rejects unknown points and non-positive phases with `PhaseLoopError`. Missing manifests produce `no_manifest` with exit `0`; unmatched points produce `not_attached` with exit `0`. Failure severity is ranked with verification failure highest, and `dispatch_phase()` stops after the first non-zero point. `run_with_retry()` retries only failures routed as `retry`, bounded by `max_attempts` and `BACKOFF_SECONDS`.
- `omp-plugin/scripts/plan_import_check.py` upper-cases ids, normalizes statement text, treats differing text for the same id as a conflict, excludes conflicted ids from `accepted`, and returns sorted output. Missing or malformed plans, roots, or decision sources exit `2`.
- `omp-plugin/scripts/planning_health.py` emits only its closed issue-code set, sorted by `(code, path, detail)`. An unparseable roadmap or unreadable/absent `phases/` suppresses roadmap-to-directory cross-checks. A consolidation map suppresses `roadmap_phase_without_dir` only when its owning directory exists; malformed or dangling maps suppress nothing.
- `omp-plugin/scripts/planning_stats.py` reports missing roadmap/state and roadmap/directory mismatches as findings, counts a plan as done only when its `SUMMARY` partner exists, and returns `git: None` when no commits payload is supplied.
- `omp-plugin/scripts/plugin_schema_check.py` implements a structural subset: `$ref` only to `#/$defs/`, plus type, `const`, `oneOf`, required/properties, `additionalProperties`, `items`, `minLength`, `pattern`, `minProperties`, and `uniqueItems`. Booleans are not integers or numbers. Missing or invalid JSON is reported per manifest; schema/input failures exit `2`.

## Connections

- All shown files use Python standard-library imports; `omp-plugin/scripts/phase_graph.py` inserts its own directory into `sys.path` and imports sibling `fsio` for locking.
- `omp-plugin/scripts/phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` by file path and caches them in module globals; `PhaseGraph` is only a type-checking import and a runtime-supplied object.
- `omp-plugin/scripts/planning_health.py` reads `ROADMAP.md`, `STATE.md`, `phases/`, and optionally `run-ledger/consolidation-map.json`; its only non-self-test write path is `--write-consolidation-map`.
- `omp-plugin/scripts/plugin_schema_check.py` loads `plugin.schema.json` and `marketplace.schema.json` from `plugins/schemas` under the root or beside the repository layout, and prunes `third_party` and `.git` during discovery.

## Review notes

- Check regex or suffix changes in `omp-plugin/scripts/orchestrate_plan_check.py`, `omp-plugin/scripts/plan_import_check.py`, and `omp-plugin/scripts/planning_health.py` against excluded directories, synthesized ids, sorting, and reference formatting.
- For `omp-plugin/scripts/phase_graph.py`, verify any `TRANSITIONS` change together with `_target()`, `_apply()`, hold-origin handling, and locked append behaviour in `append_jsonl()`.
- For `omp-plugin/scripts/phase_loop.py`, verify exit-code changes against `_SEVERITY_RANK`, `module_outcome` mapping, degraded handling, and graph-backed attempt accounting.
- For `omp-plugin/scripts/planning_health.py`, test containment with explicit `--planning`, a root that is itself `.planning`, `..` references, broken symlinks, and duplicate phase numbers.
- For `omp-plugin/scripts/plugin_schema_check.py`, remember unsupported schema keywords are ignored by `validate()` rather than enforced; review additions for path display, de-duplication, and kind inference.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
