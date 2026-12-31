<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/20)","sourcesHash":"820bf5359c82594eefcfde07aa8ef55620c8162756bd35482a5a441dc398a0a3","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/ralph_milestone_tool.py","omp-plugin/scripts/record_migrations.py","omp-plugin/scripts/review_gate.py","omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py"]} -->
# omp-plugin/scripts (14/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

`omp-plugin/scripts` contains standalone Python CLI tools for milestone looping, record migration, review gating, roadmap editing, and run dependency and graph queries over on-disk planning and run state.

## Interface

- `omp-plugin/scripts/ralph_milestone_tool.py` exports `RalphMilestoneError`, `TOOL_NAME`, `DEFAULT_REGISTRY`, `milestone_criteria`, `harden_criteria`, `read_phase_statuses`, `roadmap_body`, `run_milestone_tool`, `self_test`, and `main`. `main` dispatches `--self-test` and `run --repo`; `self_test` and `main` call `run_milestone_tool`.
- `omp-plugin/scripts/record_migrations.py` exports `MIGRATIONS`, `record_version`, `migrate_record`, `store_counts`, `migrate_store`, `self_test`, and `main`. `main` dispatches `--self-test`, `--version`, `--counts`, and `--migrate --store/--to/--out/--receipt`.
- `omp-plugin/scripts/review_gate.py` defines `ITEM_IDS`, `TOTAL`, `UsageError`, `redact`, `has_secret`, `classify_items`, `check_state`, `evaluate_checks`, `compute_score`, `build_result`, `validate_checks`, `fetch_live`, `fetch_pr_files`, and `run`. `main` calls `run` and `_record_verdicts`; `_self_test` calls `classify_items`, `build_result`, `redact`, and `validate_checks`.
- `omp-plugin/scripts/roadmap_crud.py` defines `RoadmapError`, `slugify`, `ProgressEntry`, `Phase`, `Milestone`, `RoadmapDocument`, `parse_roadmap`, `render_roadmap`, `to_model`, `phase_artifact_dir`, `phase_dir_temp_name`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, and `main`. `main` dispatches `list|add|insert|remove|rename`; `_self_test` calls the parse, render, model, and mutation functions and the CLI via `subprocess`.
- `omp-plugin/scripts/run_dag.py` defines `DagError`, `DEPS_NAME`, `SATISFYING`, `load_deps`, `declare`, `check`, and `main`. `main` dispatches `declare` and `check`.
- `omp-plugin/scripts/run_graph.py` defines `build_graph`, `query_run`, and `main`. `main` dispatches `query` and `build`; `_self_test` calls `query_run` and `build_graph`.

## Contracts

- In `omp-plugin/scripts/ralph_milestone_tool.py`, `run_milestone_tool` rejects a non-callable body and non-int or `<​1` bounds with `RalphMilestoneError` before creating a record, then creates and transitions the record to `running` and saves it before criteria work. `harden_criteria` rejects non-list criteria, non-mapping hardeners, non-callable hardeners, duplicate ids, and kinds other than `evidence`/`judgement`; unhardened judgement ids are returned in `hitl_required` and `run_milestone_tool` returns `escalated_hitl` without invoking the body. A non-`complete` loop status, a `LoopError`, criteria errors, and registry-load errors persist the record as `failed`; workbook or verdict failures after a complete loop return `rework_required` with `record_state` `failed`. `read_phase_statuses` returns `[]` when `.planning/phases` is absent and marks a phase complete only when its first `*-VERIFICATION.md` or `VERIFICATION.md` candidate has `status: passed`.
- In `omp-plugin/scripts/record_migrations.py`, `MIGRATIONS` contains only `(1, 2)`; `record_version` defaults unstamped records to `1` and rejects bool or non-int versions with `ValueError`. `migrate_record` deep-copies its input and raises `ValueError` when no step reaches the target. `migrate_store` raises `ValueError` when the source is not a directory, the destination exists, equals the source, or is inside the source; on an exception during copying it removes the created destination tree and re-raises. Its receipt sets `reconciled` only when before and after record and transition counts are equal.
- In `omp-plugin/scripts/review_gate.py`, `classify_items` marks an id checked only when every matching checkbox occurrence is ticked. `evaluate_checks` returns false when required names are absent, entries are empty, head SHAs differ or are invalid, or any state is not `success`. `compute_score` caps the score at `4` when fewer than all items are checked or evidence is false. `validate_checks` raises `UsageError` for non-array data, non-object entries, missing names, or missing status fields; `_read_text` raises `UsageError` for missing or oversized files. `main` returns `2` on `UsageError`, `3` when a live fetch degrades, `0` only for score `5`, otherwise `1`.
- In `omp-plugin/scripts/roadmap_crud.py`, `_validate_phase_name` raises `_InvalidPhaseName` for blank names or names containing any character in `_LINE_BOUNDARY_CHARS`. `_sync_progress` and the `main` mutation path raise `_UnmodelledProgressRefused` when Progress lists phase numbers with no heading. `remove_phase` and `rename_phase` raise `RoadmapError` when `phase_artifact_dir` finds a `PLAN` or `SUMMARY` file. `plan_phase_dir_renames` raises `_DirRenameRefused` for duplicate targets, existing targets outside the plan, existing temp names, or a complete phase with no directory; `execute_phase_dir_renames` renames via temp names and rolls back moved directories on failure. Without `--write`, `main` prints a diff and does not write the roadmap or execute renames.
- In `omp-plugin/scripts/run_dag.py`, `load_deps` raises `DagError` for unreadable or malformed deps data. `declare` raises `DagError` for self-dependency or a cycle detected by `_reaches`, deduplicates and sorts prerequisites, and holds a file lock across load and save. `check` returns `unknown-run` when the run is in neither records nor deps, `blocked-failed` for a `failed` or unrecognised prerequisite state, `waiting` for unsatisfied or missing prerequisites, and `ready` only when all prerequisites are `done`.
- In `omp-plugin/scripts/run_graph.py`, `_records` collects files missing `run_id` or `status`, malformed transitions, selection, verdict, checks, or evidence into `skipped` with the error instead of raising. `_evidence_node` reports an artefact as existing only when its resolved path is inside the resolved repo and is a file, and computes a sha256 digest only then. `query_run` raises `runner.RunnerError` when no readable record matches.

## Connections

- `omp-plugin/scripts/ralph_milestone_tool.py` loads `loop_wrapper`, `run_record`, `verdict_gate`, and `workbook_verifier` from sibling files via `_load_sibling`, reusing an already-loaded module for the same path when it exposes the required callables, and reads the registry at `DEFAULT_REGISTRY` through `verdict_gate.load_registry_entry`.
- `omp-plugin/scripts/record_migrations.py` uses only the standard library shown in its imports.
- `omp-plugin/scripts/review_gate.py` imports `core_contract` for `scrub` and `SECRET_PATTERNS`, invokes `gh` via `subprocess` in `_gh_json`, and dynamically loads `substrate_diff_risk` and `substrate_verdicts` siblings in `_load_sibling` and `_record_verdicts`.
- `omp-plugin/scripts/roadmap_crud.py` uses only the standard library shown in its imports and reads and writes `ROADMAP.md` and phase directories under paths derived from `--repo`, `--roadmap`, and `--phases-dir`.
- `omp-plugin/scripts/run_dag.py` inserts its own directory into `sys.path` and imports `fsio` for `atomic_write` and `locked`, and `run_record` for `list_runs`, `create_run`, `load_run`, `save_run`, and `STATES`.
- `omp-plugin/scripts/run_graph.py` inserts its own directory into `sys.path` and imports `lifecycle_fsm` and `runner`, using `runner.assert_state_path`, `runner.RunnerError`, and `runner._fixture_registry`, `runner.dispatch`, and `runner.transition` in its self-test.

## Review notes

- For `omp-plugin/scripts/ralph_milestone_tool.py`, check that sibling requirement tuples still match the attributes actually called, that every path after record creation saves a terminal record, and that the no-`workbook_checks` branch still uses the first registry workbook from `_load_entry`.
- For `omp-plugin/scripts/record_migrations.py`, check that any new `MIGRATIONS` step keeps `migrate_record` chain walking, receipt direction computation, and `by_version` counting in `store_counts` consistent, since only `(1, 2)` is registered in the given source.
- For `omp-plugin/scripts/review_gate.py`, check changes to `ITEM_IDS`, `CHECKBOX_RE`, `GREEN`, `SHA_RE`, and `EXTRA_SECRET_RES` against `classify_items`, `evaluate_checks`, `compute_score`, and the redacted output paths in `main`; also check that `_route_diff_risk` failures return the original result.
- For `omp-plugin/scripts/roadmap_crud.py`, check parse and render together, Progress synchronisation in `_sync_progress`, renumbering in `insert_phase` and `remove_phase`, and that directory rename planning uses the same temp names as execution via `phase_dir_temp_name`.
- For `omp-plugin/scripts/run_dag.py` and `omp-plugin/scripts/run_graph.py`, check that state strings compared against `run_record.STATES` and `SATISFYING` still match what `run_record` writes, and that skipped-record handling in `run_graph` still isolates one bad file from the rest of the store.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/ralph_milestone_tool.py`
- `omp-plugin/scripts/record_migrations.py`
- `omp-plugin/scripts/review_gate.py`
- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
