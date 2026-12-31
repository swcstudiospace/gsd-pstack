<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/19)","sourcesHash":"29121dbb99ce08d080b57bf1837dc6e08581bdf3e12ddcc68ab1671dc55db606","sourceSha":"19781bcba75c8d88b8959b0bf04c2596a078e4ce","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (14/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts in `omp-plugin/scripts` parse, edit, and query Core planning and run state stored as files on disk.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, `_rollback_phase_dir_renames`; CLI `list|add|insert|remove|rename` and `--self-test`, called from its `main`.
- `omp-plugin/scripts/run_dag.py`: `DagError`, `load_deps`, `declare`, `check`; CLI `declare|check` and `--self-test`.
- `omp-plugin/scripts/run_graph.py`: `build_graph`, `query_run`; CLI `query|build` and `--self-test`.
- `omp-plugin/scripts/run_reaper.py`: `scan`, `reap`, `exercise`, `DEFAULT_TTL_SECONDS`; CLI `scan|reap|exercise` and `--self-test`.
- `omp-plugin/scripts/run_record.py`: `RunRecordError`, `DuplicateRunError`, `IllegalTransitionError`, `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`; CLI `create|show|list|resumable|scan` and `--self-test`.
- `omp-plugin/scripts/run_resume.py`: `checkpoints_for`, `plan`, `exercise`, `FIXTURE_STEPS`; CLI `plan|checkpoint|exercise` and `--self-test`.

## Contracts

- `omp-plugin/scripts/roadmap_crud.py`: mutations are dry-run unified diffs unless `--write` is given; `--write` with `--dry-run` is a parser error. `parse_roadmap` records Progress-listed numbers lacking a `### Phase N:` heading, and `_sync_progress` plus the `main` pre-mutation check refuse such documents with exit 2. `_validate_phase_name` rejects empty names and names containing any `str.splitlines` boundary character. `remove_phase` and `rename_phase` refuse when `phase_artifact_dir` finds `PLAN` or `SUMMARY` in the matching directory. `insert_phase` rejects numbers outside `1..max+1`. Directory renumbering is planned before mutation, refused with exit 2 and no writes on existing targets, duplicate targets, or missing directories for `complete` phases; execution uses temporary names and rolls back on failure, including rolling back after a failed ROADMAP write.
- `omp-plugin/scripts/run_dag.py`: `declare` refuses self-dependency and any cycle detected by reachability, deduplicates and sorts prerequisites, and holds a lock during load-check-save. `check` returns `unknown-run`, `ready` only when every prerequisite state is `done`, `waiting` for `planned`, `running`, or `missing` prerequisites, and `blocked-failed` for `failed` or unrecognised states.
- `omp-plugin/scripts/run_graph.py`: unreadable or malformed records are collected in `skipped` and excluded; `query_run` raises `RunnerError` when no readable record matches. Artefact evidence is resolved under the repository root and hashed with SHA-256 only when the resolved file exists inside the repository.
- `omp-plugin/scripts/run_reaper.py`: `scan` classifies files as `orphan`, `live`, `terminal`, or `unrecognised` from the newer of the last transition timestamp and the newest bus event. `reap` reclassifies each orphan immediately before calling `runner.transition` to `failed` with `expect_transitions`, and records reclassified or failed collections under `skipped`; `dry_run` reports orphans without transitioning them.
- `omp-plugin/scripts/run_record.py`: `create_run` requires `run_id`, `tool`, and `selection`, writes a `planned` record, and maps an existing file to `DuplicateRunError`. `_validate_record` enforces `STATES`, `SELECTION_MODES`, verdict list shape, numeric timestamps, and strips `_`-prefixed keys. `transition` permits only `planned->running` and `running->done|failed`, mutates in memory only, and requires a registry `entry` plus `verdict_gate.assert_completable` for `done`. `scan_single_writer` exempts only `run_record.py` and `verdict_gate.py` from its write-pattern scan.
- `omp-plugin/scripts/run_resume.py`: a step is checkpointed only when a `run.checkpoint` event with that step exists; `resume_from` is the first supplied step not checkpointed, and `ready_for_verifying` requires status `running` with no outstanding step.

## Connections

- `omp-plugin/scripts/roadmap_crud.py` depends only on the standard library shown, reading and writing `.planning/ROADMAP.md` and directories under `.planning/phases/` by default.
- `omp-plugin/scripts/run_dag.py` inserts its own directory into `sys.path` and imports `fsio` for locking and atomic writes and `run_record` for `list_runs` and `STATES`; declarations live in `run-deps.json` beside the state directory.
- `omp-plugin/scripts/run_graph.py` imports `lifecycle_fsm` and `runner`, locating records through `runner.assert_state_path(repo, Path(".gsd"))` and globbing `*/runs/*.json`.
- `omp-plugin/scripts/run_reaper.py` imports `lifecycle_events`, `runner`, and `tool_registry`; it reads bus events for heartbeats and delegates collection to `runner.transition`.
- `omp-plugin/scripts/run_record.py` imports `fsio` and loads `verdict_gate.py` lazily by file path inside `_load_verdict_gate`, adapting arguments to `assert_completable` by inspected parameter names.
- `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`, reading state through `runner.resume` and checkpoints through `lifecycle_events.events_for`.

## Review notes

- Check regex and renumbering changes in `omp-plugin/scripts/roadmap_crud.py` against both the parse-time `unmodelled_progress_nums` snapshot and the live `_sync_progress` fallback, and verify `changes` snapshots are taken before `insert_phase` or `remove_phase` mutates numbers.
- Check `_rename_source_dir` and `plan_phase_dir_renames` together: slug ownership, numeric-only fallback, temporary-name collision checks, and multi-pass rollback must stay consistent.
- Check any new state value against `omp-plugin/scripts/run_dag.py` handling of unknown states, `omp-plugin/scripts/run_record.py` `LEGAL_EDGES`, and `omp-plugin/scripts/run_reaper.py` use of `runner.TERMINAL`.
- Check changes to record fields against `_validate_record`, `_dump` key stripping, and the separate runner record shape used by `omp-plugin/scripts/run_graph.py` and `omp-plugin/scripts/run_reaper.py`.
- Check clock injection points (`now` in `omp-plugin/scripts/run_record.py`, `now` and `ttl` in `omp-plugin/scripts/run_reaper.py`) and sorted iteration where deterministic output is produced.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
