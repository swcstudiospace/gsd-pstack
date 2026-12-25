<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/16)","sourcesHash":"0e48abb9a8160ce8d2ed9b6d00d773544afcc9c6e91e025c619b1e7b7da4f1a8","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/plan_import_check.py","omp-plugin/scripts/planning_health.py","omp-plugin/scripts/planning_stats.py","omp-plugin/scripts/plugin_schema_check.py"]} -->
# omp-plugin/scripts (8/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts are host-independent, stdlib-only checkers and state kernels for orchestrate adapters, phase execution, imported plans, and `.planning/` trees in `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/orchestrate_plan_check.py`: `check_orchestrate_tree(root)` returns sorted `{adapters, findings}`; CLI requires `--root`, or `--self-test`. Adapters are immediate subdirectories of the first existing candidate among `adapters/`, `scripts/adapters/`, and `skills/orchestrate/scripts/adapters/`, or the root itself if named `adapters`.
- `omp-plugin/scripts/phase_graph.py`: `PhaseGraph(root, graph)`, `Node`, `GraphError`, `Refused`, `read_jsonl(path)`, and `append_jsonl(path, records)`; CLI has `show [--root] [--graph]` and `--self-test`. Composite methods include `activate`, `hold`, `repropose`, `land`, and `begin_attempt`.
- `omp-plugin/scripts/phase_loop.py`: `dispatch_point(...)`, `dispatch_phase(...)`, `step_report()`, `classify_worker_failure(...)`, `route_worker_failure(...)`, and `run_with_retry(...)`; CLI provides `points`, `dispatch`, `dispatch-phase`, `classify`, and `--self-test`.
- `omp-plugin/scripts/plan_import_check.py`: `extract_entries(text)`, `parse_plan_json(data, source)`, `load_plan(path)`, `load_decisions(root)`, and `check_plan(entries, decisions)`; CLI requires `--plan`, defaults `--root` to `.`.
- `omp-plugin/scripts/planning_health.py`: `check_planning_dir(planning, containment_root)`, `check_repo(repo_root)`, `parse_roadmap_phases(text)`, `parse_state_refs(text)`, `build_consolidation_map(planning)`, and `write_consolidation_map(planning)`; CLI accepts a positional repo root, `--root`/`--repo`, explicit `--planning`, `--write-consolidation-map`, and `--self-test`.
- `omp-plugin/scripts/planning_stats.py`: `compute_stats(root, commits, has_commits)`, `parse_roadmap(text)`, `parse_commits(raw)`, and `count_requirements(text)`; CLI requires `--root`, optionally `--commits-file`.
- `omp-plugin/scripts/plugin_schema_check.py`: `validate(instance, schema, root, path)`, `discover(base)`, `check_manifests(paths, schemas, root)`, `load_schemas(...)`, and `expand_paths(...)`; CLI takes manifest files/directories or discovers them under `--root`.

## Contracts

- Deterministic output: adapters, findings, issues, phases, and JSON keys are sorted in the shown implementations; several `main` functions return `0` for clean, `1` for findings/failure, and `2` for usage or malformed input, with JSON errors on stderr where implemented.
- `omp-plugin/scripts/orchestrate_plan_check.py` accepts either a valid `contract.json` with non-empty `stdin`/`stdout` strings and unique integers in `0..255`, or source advertisement via its stdin/stdout/exit regexes; missing pieces produce `missing_contract_*`, and malformed manifests produce `malformed_contract`. Undisclosed fields are `null` or `[]`.
- `omp-plugin/scripts/phase_graph.py` folds an append-only JSONL log from `proposed` through `TRANSITIONS`; illegal transitions raise `Refused`, malformed or inconsistent logs raise `GraphError`, `LAND` requires a non-empty evidence reference, `RESUME` returns to the recorded hold origin, and `expect_seq` refuses a send when history length changed. An unterminated final line is ignored by `read_jsonl` and truncated by the next `append_jsonl`.
- `omp-plugin/scripts/phase_loop.py` validates the point and positive integer phase, distinguishes `no_manifest`/`not_attached` (exit `0`) from manifest findings (exit `1`), maps chain outcomes to exit codes `3`–`6`, selects the worst by `_SEVERITY_RANK`, and retries only failures whose route is `retry` below `max_attempts`, sleeping via `BACKOFF_SECONDS`.
- `omp-plugin/scripts/plan_import_check.py` upper-cases ids, normalises text by stripping the id token, backticks, asterisks, case, whitespace, and edge punctuation; duplicate plan ids or mismatches against the first-seen locked decision become conflicts, and conflicted ids are removed from `accepted`.
- `omp-plugin/scripts/planning_health.py` uses the closed `CODES` tuple; cross-checks are skipped when ROADMAP is unparseable or `phases/` is absent/not a directory, consolidation suppression applies only when the map entry resolves to an existing owning directory, and STATE references must resolve inside the computed containment root.
- `omp-plugin/scripts/plugin_schema_check.py` implements only the shown schema subset: `#/$defs/` `$ref`, `const`, `oneOf`, `type`, `minLength`, `pattern`, `uniqueItems`, `items`, `required`, `properties`, `additionalProperties`, and `minProperties`.

## Connections

- `omp-plugin/scripts/phase_graph.py` inserts its own directory into `sys.path` and imports sibling `fsio` for `fsio.locked`; no caller inside this set imports it at runtime, while `omp-plugin/scripts/phase_loop.py` imports `PhaseGraph` only under `TYPE_CHECKING` and otherwise receives it as an optional argument.
- `omp-plugin/scripts/phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` by file path via `importlib`, calling `load`, `validate`, `chosen_entries`, `run_chain`, `manifest_path`, `module_outcome`, `route_for_failure`, and `FAILURE_CLASSES`.
- `omp-plugin/scripts/planning_health.py` and `omp-plugin/scripts/planning_stats.py` independently parse the same ROADMAP/phase-directory shapes; `omp-plugin/scripts/plugin_schema_check.py` locates `plugin.schema.json` and `marketplace.schema.json` under `plugins/schemas/`, `schemas/`, or relative to the script location.

## Review notes

- Check regex and exclusion changes carefully in `omp-plugin/scripts/orchestrate_plan_check.py` (`_EXCLUDED_DIRS`, source suffixes) and Markdown/id parsing in `omp-plugin/scripts/plan_import_check.py`, since small pattern changes silently add or drop entries.
- For `omp-plugin/scripts/phase_graph.py`, verify any transition change against both `TRANSITIONS`/`_target` and `fold` re-validation, plus lock, `fsync`, and truncated-tail handling.
- For `omp-plugin/scripts/phase_loop.py`, test severity ordering, degraded versus verification-failing entries, early stop in `dispatch_phase`, and graph-backed attempt counting across restarts.
- For `omp-plugin/scripts/planning_health.py`, exercise symlink, `..`, doubled-slash, bare `.planning`, explicit `--planning`, and consolidation-map cases; its hardcoded `_CONSOLIDATION_TABLE` and owner anchors must stay aligned with STATE.md.
- For `omp-plugin/scripts/planning_stats.py` and `omp-plugin/scripts/plugin_schema_check.py`, confirm counting boundaries (checked checklist entries, PLAN/SUMMARY pairing, commit payload shapes) and that unsupported schema keywords are not assumed to be enforced.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/plan_import_check.py`
- `omp-plugin/scripts/planning_health.py`
- `omp-plugin/scripts/planning_stats.py`
- `omp-plugin/scripts/plugin_schema_check.py`
