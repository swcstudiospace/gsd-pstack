<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/18)","sourcesHash":"44456ac9c797d316f98e227b4abf972bfe453f3a72d65c76002f278ab57f5943","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (13/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module group provides command-line and library tools for editing roadmap phases and for storing, querying, resuming, and collecting Core tool-run records.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: exports `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, and `phase_dir_temp_name`. Its CLI provides `list|add|insert|remove|rename` and `--self-test`; mutations print a unified diff unless `--write` is given, and `list` prints the model as JSON.
- `omp-plugin/scripts/run_graph.py`: exports `build_graph` and `query_run`. Its CLI provides `query <​run_id>`, `build`, and `--self-test`.
- `omp-plugin/scripts/run_reaper.py`: exports `scan`, `reap`, `exercise`, and `DEFAULT_TTL_SECONDS = 3600`. Its CLI provides `scan`, `reap`, and `exercise`; the entry point is wrapped by `runner.run_cli`.
- `omp-plugin/scripts/run_record.py`: exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, plus `STATES`, `LEGAL_EDGES`, `RESUMABLE_STATES`, and `ALLOWED_WRITERS`. Its CLI provides `create`, `show`, `list`, `resumable`, `scan`, and `--self-test`.
- `omp-plugin/scripts/run_resume.py`: exports `checkpoints_for`, `plan`, `exercise`, and `FIXTURE_STEPS`. Its CLI provides `plan`, `checkpoint`, and `exercise`; the entry point is wrapped by `runner.run_cli`.

## Contracts

- In `omp-plugin/scripts/roadmap_crud.py`, `--write` and `--dry-run` together are a parser error. `_validate_phase_name` rejects empty names and names containing any `str.splitlines()` boundary character via `_InvalidPhaseName` (exit 2). Mutations other than `list` first refuse, via `_UnmodelledProgressRefused` (exit 2), when a case/space-tolerant raw Progress scan finds phase numbers with no `### Phase N:` heading; `_sync_progress` repeats that check before rebuilding Progress entries. `remove_phase` and `rename_phase` refuse via `_guard_no_artifacts` when the phase's directory holds a file whose uppercased name contains `PLAN` or `SUMMARY`. `insert_phase` rejects numbers outside `1..max+1`; unknown phases and milestones raise `RoadmapError` (exit 1 in `main`), while `_DirRenameRefused`, unmodelled-Progress, and invalid-name errors exit 2. On `--write`, renames execute before the roadmap write; a failed roadmap write triggers `_rollback_phase_dir_renames`.
- In `omp-plugin/scripts/run_graph.py`, `_validate_record` raises `ValueError` for malformed `transitions`, `selection`, `verdict`, `verdict.checks`, or check `evidence`. `_records` collects unreadable or non-conforming files under `skipped` and continues. `query_run` raises `runner.RunnerError` when no readable record matches. Artefact evidence is digested with SHA-256 only when the resolved target is the repo root or inside it and is a file.
- In `omp-plugin/scripts/run_reaper.py`, `_classify_file` labels files `orphan`, `live`, `terminal`, or `unrecognised`; age is `now` minus the newer of the last transition stamp and the run's newest bus-event stamp, and `orphan` requires `age > ttl`. `reap` reclassifies each orphan immediately before collecting and skips it if the class changed, passes `expect_transitions` to `runner.transition`, and records `GateRefused`/`RunnerError` outcomes under `skipped`.
- In `omp-plugin/scripts/run_record.py`, `create_run` requires `run_id`, `tool`, and `selection`, writes state `planned` through a staged file published with `os.link`, and raises `DuplicateRunError` on `FileExistsError`. `_validate_record` strips keys starting with `_`. `LEGAL_EDGES` allows only `planned -> running` and `running -> done|failed`; `transition` to `done` requires `entry` and calls the gate before mutating state. `save_run` validates, updates `updated_at`, and writes via `fsio.atomic_write`. `scan_single_writer` flags write-pattern lines targeting `.gsd/runs` in `omp-plugin/scripts/*.py` and `tests/*.py` except files named in `ALLOWED_WRITERS`.
- In `omp-plugin/scripts/run_resume.py`, `plan` marks a step checkpointed only when a `run.checkpoint` event with that step exists in bus order; `resume_from` is the first listed step not in that set, and `ready_for_verifying` requires status `running` with no outstanding step.

## Connections

- `omp-plugin/scripts/roadmap_crud.py` uses only the standard library and operates on `.planning/ROADMAP.md` and directories under `.planning/phases/`.
- `omp-plugin/scripts/run_graph.py` inserts its own directory into `sys.path` and imports `lifecycle_fsm` and `runner`; it reads run files matched by `*/runs/*.json` under the state path returned by `runner.assert_state_path(repo, Path(".gsd"))`.
- `omp-plugin/scripts/run_reaper.py` imports `lifecycle_events`, `runner`, and `tool_registry`; `main` loads the registry from `--registry` or a path relative to the script's parents. It is a caller of `runner.transition`, `runner.find_run`, and `runner.TERMINAL`.
- `omp-plugin/scripts/run_record.py` imports `fsio` from its own directory and lazily loads the sibling `verdict_gate.py` by path inside `_load_verdict_gate`, registering it as `sys.modules["verdict_gate"]`.
- `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`, and calls `runner.resume`, `lifecycle_events.events_for`, `lifecycle_events.record_checkpoint`, and `lifecycle_events.drive_transition`.

## Review notes

- For `omp-plugin/scripts/roadmap_crud.py`, check that Progress regeneration, phase renumbering, and `plan_phase_dir_renames` stay in agreement; that planner and executor derive temp names from the same `phase_dir_temp_name(source, index)`; and that `_rename_source_dir` never claims a directory whose suffix is another phase's slug.
- For `omp-plugin/scripts/run_graph.py`, check changes to `_validate_record` against the record fields consumed in `_run_subgraph`, and keep artefact resolution confined to the repo before any file read.
- For `omp-plugin/scripts/run_reaper.py`, check stamp parsing (`%Y-%m-%dT%H:%M:%SZ`), the `age > ttl` boundary, heartbeat merging, and the reclassification immediately before `runner.transition`.
- For `omp-plugin/scripts/run_record.py`, check `LEGAL_EDGES` against every caller of `transition`, the parameter-name mapping in `_assert_completable` against the actual `verdict_gate.assert_completable` signature, and `_WRITE_RE`/`RUNS_MARKER` coverage in `scan_single_writer`.
- For `omp-plugin/scripts/run_resume.py`, check that duplicate or out-of-order checkpoint events do not change `resume_from`, since `plan` tests membership in a set built from bus order.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
