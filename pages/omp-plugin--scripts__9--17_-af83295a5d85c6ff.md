<!-- openwiki:v1 {"module":"omp-plugin/scripts (9/17)","sourcesHash":"eb983729119f68f080b1def71afab3c0da1a3290cdad3f9429730c84fe761ad7","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py"]} -->
# omp-plugin/scripts (9/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides host-independent, mostly read-only checkers and state kernels for orchestration adapters, phase execution, imported plans, planning trees, and plugin manifests in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree(root)` returns sorted adapters and findings; CLI requires `--root` unless `--self-test` is used.
- `omp-plugin/scripts/phase_graph.py`: `read_jsonl(path)`, `append_jsonl(path, records)`, `Node`, and `PhaseGraph(root, graph)` with `fold()`, `node()`, `send()`, `activate()`, `hold()`, `repropose()`, `land()`, and `begin_attempt()`; CLI supports `show` and `--self-test`.
- `omp-plugin/scripts/phase_loop.py`: `dispatch_point()`, `dispatch_phase()`, `step_report()`, `classify_worker_failure()`, `route_worker_failure()`, and `run_with_retry()`; CLI supports `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`.
- `omp-plugin/scripts/plan_import_check.py`: `extract_entries()`, `parse_plan_json()`, `load_plan()`, `load_decisions()`, and `check_plan()` compare plan entries with locked decisions; CLI requires `--plan`.
- `omp-plugin/scripts/planning_health.py`: `parse_roadmap_phases()`, `parse_state_refs()`, `check_planning_dir()`, `check_repo()`, `build_consolidation_map()`, and `write_consolidation_map()`; CLI accepts a path, `--root`/`--repo`, `--planning`, `--write-consolidation-map`, and `--self-test`.
- `omp-plugin/scripts/planning_stats.py`: `parse_roadmap()`, `parse_roadmap_phases()`, `count_requirements()`, `parse_commits()`, and `compute_stats()`; CLI requires `--root`, with optional `--commits-file`.
- `omp-plugin/scripts/plugin_schema_check.py`: `validate()`, `discover()`, `infer_kind()`, `check_manifests()`, `load_schemas()`, and `expand_paths()`; CLI accepts manifest paths or directories, `--root`, schema overrides, and `--self-test`.

## Contracts

Adapters in `orchestrate_plan_check.py` must advertise stdin, stdout, and exit codes through `contract.json` or recognized source patterns; manifest exit codes must be unique integers from 0 to 255 after de-duplication and sorting, while undisclosed values become `null` or `[]`.

`phase_graph.py` folds an append-only JSON-lines log into node state. Transitions must match `TRANSITIONS`, sequence numbers, prior state, and computed target; `LAND` requires a non-empty evidence reference, `RESUME` returns to the recorded hold origin, and illegal or inconsistent transitions raise `GraphError` or its subclass `Refused`. `send()` checks state under a lock and can reject stale callers through `expect_seq`.

`phase_loop.py` validates invocation points and positive phase numbers, preserves failure severity through `_worse()`, treats missing manifests as `no_manifest`, reports unattached points explicitly, retries only failures routed as retryable, and enforces the attempt limit from the loaded contract module.

`plan_import_check.py` upper-cases identifiers, normalizes statement text, treats equal locked text as accepted, reports differing locked or duplicate plan text as conflicts, and excludes conflicted identifiers from `accepted`.

`planning_health.py` cross-checks roadmap phases, numbered phase directories, orphan artifacts, duplicate phase numbers, and `STATE.md` references. References are resolved against the planning directory and must remain inside the containment root; consolidation-map suppression applies only when the mapped owning directory exists.

`planning_stats.py` distinguishes progress from findings: missing roadmap or state files and roadmap/directory mismatches are findings, while unchecked phases and unfinished plans are only counts.

`plugin_schema_check.py` implements a structural subset of JSON Schema, including `$ref` to `#/$defs/`, `const`, `oneOf`, types, string constraints, array item checks, required fields, and `additionalProperties`; booleans are not accepted as integers or numbers.

Most CLIs return 0 for success, 1 for findings or failures, and 2 for usage or malformed input. `phase_loop.py` also returns 3 through 6 for skill, workbook, verification, and chain failures.

## Connections

These modules use Python standard-library facilities for argument parsing, JSON, regular expressions, filesystem traversal, subprocess-based self-tests, and temporary fixtures.

`phase_graph.py` inserts its own directory into `sys.path` and imports the sibling `fsio` module for locked appends. `phase_loop.py` dynamically loads sibling `core_contract.py` and `skill_chains.py`, and optionally receives a `PhaseGraph` object for persisted retry attempts.

`planning_health.py` reads roadmap, state, phase-directory, and consolidation-map files. `plugin_schema_check.py` loads plugin and marketplace schemas from candidate schema directories and discovers `plugin.json` and `marketplace.json`, pruning `third_party` and `.git`.

## Review notes

Check deterministic ordering of adapters, findings, issues, results, and JSON keys when output construction changes. Preserve exclusions for hidden, test, support, and `node_modules` directories where present.

For graph changes, test sequence continuity, hold-origin restoration, gate handling, evidence requirements, duplicate or interrupted log lines, and `expect_seq` rejection. For retry changes, test attempt counting across `REPROPOSE`, hold insertion, backoff indexing, and spent budgets.

For planning changes, test containment with `..`, doubled slashes, bare `.planning`, broken symlinks, unreadable directories, duplicate phase numbers, and mappings whose target directory is absent.

For schema changes, verify boolean-versus-number handling, unresolved references, `oneOf` match counts, duplicate array items, and de-duplication of manifest paths.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
