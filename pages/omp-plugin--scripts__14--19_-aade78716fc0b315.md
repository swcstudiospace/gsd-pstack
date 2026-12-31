<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/19)","sourcesHash":"170581e854cc0c4d9918f3e0be35393cfbdad7e7b3063c71563f55265ab89aec","sourceSha":"d92724a2ba4756440d4f481398b81020dfbbce97","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_observability.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (14/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides command-line tools and libraries for editing ROADMAP phases and for storing, checking, and inspecting Core run records.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: exports `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, and `main` with commands `list|add|insert|remove|rename` plus `--self-test`; callers are its CLI and its embedded self-test via `subprocess`.
- `omp-plugin/scripts/run_dag.py`: exports `load_deps`, `declare`, `check`, and `DagError`; CLI commands `declare` and `check` print JSON scheduling verdicts.
- `omp-plugin/scripts/run_graph.py`: exports `build_graph` and `query_run`; CLI commands `query` and `build`.
- `omp-plugin/scripts/run_observability.py`: exports `health`, `costs`, and `query`; CLI commands `health`, `costs`, `query`.
- `omp-plugin/scripts/run_reaper.py`: exports `scan`, `reap`, and `exercise`; CLI commands `scan`, `reap`, `exercise`.
- `omp-plugin/scripts/run_record.py`: exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, and error types `RunRecordError`, `DuplicateRunError`, `IllegalTransitionError`; CLI commands `create|show|list|resumable|scan`.
- `omp-plugin/scripts/run_resume.py`: exports `checkpoints_for`, `plan`, and `exercise`; CLI commands `plan`, `checkpoint`, `exercise`.

## Contracts

- `omp-plugin/scripts/roadmap_crud.py` mutates only on `--write`; otherwise it prints a unified diff and planned `dir rename:` lines. `--write` with `--dry-run` is a parser error. `RoadmapError` exits 1; `_InvalidPhaseName`, `_UnmodelledProgressRefused`, and `_DirRenameRefused` exit 2. Phase names that are empty or contain any `str.splitlines()` boundary character raise `_InvalidPhaseName`. If Progress lists a phase number with no `### Phase N:` heading, mutation raises `_UnmodelledProgressRefused` before rendering. `remove_phase` and `rename_phase` raise `RoadmapError` when `phase_artifact_dir` finds a matching directory containing a file whose uppercased name contains `PLAN` or `SUMMARY`. `insert_phase` raises `RoadmapError` for numbers outside `1..max+1`; `add_phase` raises it for an unknown milestone ref.
- `omp-plugin/scripts/run_record.py` validates run ids against `[A-Za-z0-9][A-Za-z0-9._-]{0,80}` with no `.json` suffix, requires non-empty tools and known selection modes, and requires a rationale for `autonomous`. `_validate_record` strips keys starting with `_`. Legal edges are only `planned->running`, `running->done`, and `running->failed`; other edges raise `IllegalTransitionError`. `create_run` publishes via a staged file and `os.link`, converting `FileExistsError` to `DuplicateRunError`. Transition to `done` requires an `entry` and calls `verdict_gate.assert_completable`; a missing or unloadable gate raises `RunRecordError`.
- `omp-plugin/scripts/run_dag.py` refuses self-dependency and any cycle reachable in the trial graph with `DagError`; malformed deps JSON or rows also raise `DagError`. `check` returns `ready` only when every prerequisite state equals `done`, `blocked-failed` for `failed` or unknown record states, `waiting` otherwise, and `unknown-run` when the run is in neither records nor deps.
- `omp-plugin/scripts/run_graph.py` and `omp-plugin/scripts/run_observability.py` skip records that fail parsing or shape checks and report them under `skipped`. In `run_observability.py`, artefact-free runs with no activity, future stamps, or gaps over `stall_after` classify as `stalled`; `costs` sets `reconciled` only when attributed totals equal the independent raw recount.

## Connections

- `omp-plugin/scripts/roadmap_crud.py` operates on `.planning/ROADMAP.md` and `.planning/phases/` under `--repo`, using only the standard library.
- `omp-plugin/scripts/run_dag.py` writes `<​state-dir>/run-deps.json` beside the run store, imports sibling `fsio` for locking and atomic writes, and reads records through `run_record.list_runs`.
- `omp-plugin/scripts/run_graph.py`, `omp-plugin/scripts/run_observability.py`, `omp-plugin/scripts/run_reaper.py`, and `omp-plugin/scripts/run_resume.py` read runner records under `.gsd/<​tool>/runs/*.json` via `runner.assert_state_path`, `runner.find_run`, `runner.resume`, or `runner.transition`; the latter three also read lifecycle-bus events via `lifecycle_events`.
- `omp-plugin/scripts/run_record.py` stores records under `.gsd/runs` by default, uses `fsio.atomic_write`, and lazily loads sibling `verdict_gate.py` by path at `done` time.

## Review notes

- When `omp-plugin/scripts/roadmap_crud.py` renumbering changes, check that Progress entries, phase numbers, and `plan_phase_dir_renames` snapshots stay consistent, that directory renames still go through `phase_dir_temp_name` with rollback on failure, and that no write occurs before the D-GUARD and collision checks pass.
- When `omp-plugin/scripts/run_record.py` transitions change, check `LEGAL_EDGES`, the gated `done` path, and that `scan_single_writer` still flags write calls targeting `.gsd/runs` outside `ALLOWED_WRITERS`.
- When stamp or heartbeat logic changes in `omp-plugin/scripts/run_observability.py` or `omp-plugin/scripts/run_reaper.py`, check `_parse_stamp` handling, future-stamp capping, and the orphan recheck immediately before `runner.transition` with `expect_transitions`.
- When `omp-plugin/scripts/run_graph.py` evidence handling changes, check that artefact paths are resolved inside the repo before hashing and that missing or outside-repo artefacts report `exists: False` with no digest.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_observability.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
