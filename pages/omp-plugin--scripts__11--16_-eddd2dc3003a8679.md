<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/16)","sourcesHash":"f9f230651b4beaf814cd043aa89f8e31548ec649162dae7393f5a6aa32a54b5f","sourceSha":"59c8d5f23a11da0f68f3fb33a3ecda1fbaa85fdc","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (11/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides command-line and library tools for editing roadmap phases and for inspecting, recording, reaping, and resuming Core runs.

Interface

- `omp-plugin/scripts/roadmap_crud.py`: exports `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, and `main`. Its CLI provides `list`, `add`, `insert`, `remove`, and `rename`, plus `--self-test`; `main` invokes the parsing, mutation, rendering, and directory-rename functions.
- `omp-plugin/scripts/run_graph.py`: exports `build_graph`, `query_run`, and `main` with `query` and `build` commands. `query_run` and `build_graph` call `_records` and `_run_subgraph`; `main` prints one run subgraph or a whole-store summary.
- `omp-plugin/scripts/run_reaper.py`: exports `scan`, `reap`, `exercise`, and `main` with `scan`, `reap`, and `exercise` commands. `reap` calls `scan`, re-classifies each orphan before collecting it, and calls `runner.transition`.
- `omp-plugin/scripts/run_record.py`: exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, and `main` with `create`, `show`, `list`, `resumable`, and `scan` commands.
- `omp-plugin/scripts/run_resume.py`: exports `checkpoints_for`, `plan`, `exercise`, and `main` with `plan`, `checkpoint`, and `exercise` commands. `plan` calls `runner.resume` and `checkpoints_for`; the CLI checkpoint command calls `lifecycle_events.record_checkpoint`.

Contracts

- `omp-plugin/scripts/roadmap_crud.py`: mutations are dry-run prints of a unified diff unless `--write` is given; `--write` with `--dry-run` is a parser error. `RoadmapError` exits 1 in `main`; `_InvalidPhaseName`, `_UnmodelledProgressRefused`, and `_DirRenameRefused` exit 2; a missing roadmap file exits 1. Phase names that are empty after stripping or contain any character in `_LINE_BOUNDARY_CHARS` are rejected. Before non-`list` commands and inside `_sync_progress`, progress numbers with no parsed phase heading raise `_UnmodelledProgressRefused`. `remove_phase` and `rename_phase` call `_guard_no_artifacts`, which raises `RoadmapError` when `phase_artifact_dir` finds a matching directory containing a file whose uppercase name contains `PLAN` or `SUMMARY`. `insert_phase` rejects numbers outside `1..max_num + 1`. `plan_phase_dir_renames` raises `_DirRenameRefused` for duplicate targets, an existing target outside the plan sources, an existing temporary directory, or a `complete` renumbered phase with no source directory. `execute_phase_dir_renames` moves sources to temporary names before targets and, on exception, rolls back moved targets and remaining temporary directories.
- `omp-plugin/scripts/run_graph.py`: `_records` skips files that fail reading, JSON parsing, `run_id`/`status` presence, or `_validate_record`, collecting `{path, error}` entries. `query_run` raises `runner.RunnerError` when no readable record matches. `_evidence_node` hashes an artefact only when its resolved path is the repo or inside the repo and is a file; otherwise it reports `exists: False` and `digest: None`.
- `omp-plugin/scripts/run_reaper.py`: `_classify_file` returns `unrecognised` for unreadable JSON, wrong record shape, unknown status, or no parseable last-transition timestamp; `terminal` for statuses in `runner.TERMINAL`; otherwise `orphan` when `now - max(last transition stamp, heartbeat stamp)` exceeds the TTL, else `live`. `reap` re-classifies an orphan immediately before calling `runner.transition(..., "failed", ...)` and records reclassification or `runner.GateRefused`/`runner.RunnerError` under `skipped`.
- `omp-plugin/scripts/run_record.py`: `create_run` stages the record and publishes it with `os.link`, translating `FileExistsError` to `DuplicateRunError`. `_validate_record` requires the `run_id` pattern, a non-empty tool, a state in `STATES`, a valid selection, list-of-object verdicts, numeric timestamps, and drops keys starting with `_`. `transition` allows only `planned -> running` and `running -> done|failed`; `done` without `entry` raises `RunRecordError`, and `_load_verdict_gate` raises `RunRecordError` if the sibling gate file is missing or unloadable. `transition` changes only the in-memory record; `save_run` validates, updates `updated_at`, and writes through `fsio.atomic_write`. `list_runs` prints invalid records as stderr warnings and omits them.
- `omp-plugin/scripts/run_resume.py`: `plan` sets `resume_from` to the first supplied step absent from the checkpoint set and sets `ready_for_verifying` only when the runner status is `running` and `resume_from` is `None`.

Connections

- `omp-plugin/scripts/roadmap_crud.py` uses only the standard library and operates on `.planning/ROADMAP.md` and `.planning/phases` by default, resolved from `--repo`, `--roadmap`, and `--phases-dir`.
- `omp-plugin/scripts/run_graph.py` inserts its script directory into `sys.path` and imports `lifecycle_fsm` and `runner`; it reads run files matched by `runner.assert_state_path(repo, Path(".gsd"))` glob `*/runs/*.json`.
- `omp-plugin/scripts/run_reaper.py` imports `lifecycle_events`, `runner`, and `tool_registry`; `main` loads the registry from `--registry` or `tool_registry.REGISTRY_REL` relative to the repository layout derived from `__file__`.
- `omp-plugin/scripts/run_record.py` imports `fsio`, defaults records to `.gsd/runs`, and lazily loads `verdict_gate.py` from its own directory during completion. `scan_single_writer` scans only `omp-plugin/scripts/*.py` and `tests/*.py` under the given root.
- `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`, joining `runner.resume` output with `lifecycle_events.events_for` checkpoint events.

Review notes

- For `omp-plugin/scripts/roadmap_crud.py`, check parse/render round-tripping, progress synchronisation after renumbering, guard execution before any write, directory-rename planning before mutation, and exit-code mapping for each exception class.
- For `omp-plugin/scripts/run_graph.py` and `omp-plugin/scripts/run_reaper.py`, check that runner-record validation stays aligned with the fields actually consumed, malformed files remain skipped or `unrecognised` rather than aborting the store scan, and artefact paths cannot resolve outside the repo.
- For `omp-plugin/scripts/run_record.py`, check changes against the separate record shape and state names used there rather than the `runner` records, the exclusive-create path, the `done` gate adaptation in `_assert_completable`, and the line-based limits of `scan_single_writer`.
- For `omp-plugin/scripts/run_reaper.py` and `omp-plugin/scripts/run_resume.py`, check TTL and timestamp handling, heartbeat use, step ordering, and that reclassification or runner errors leave the affected run uncollected.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
