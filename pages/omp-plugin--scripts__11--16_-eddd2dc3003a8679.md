<!-- openwiki:v1 {"module":"omp-plugin/scripts (11/16)","sourcesHash":"2ce4b53eac2afe104cddb45d25c0a8c081a154cd04adcfdbb5cc68f6336cd828","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (11/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides command-line and library tooling for editing `ROADMAP.md` phase structure and for creating, querying, resuming, and reaping Core run records stored on disk.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: exports `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, `phase_dir_temp_name`, and `main`. Its CLI provides `list|add|insert|remove|rename` and `--self-test`; within the shown source, only `main` and `_self_test` call the mutation and rename-planning functions.
- `omp-plugin/scripts/run_graph.py`: exports `build_graph(repo)` and `query_run(repo, run_id)`. Its CLI provides `build`, `query <​run_id>`, and `--self-test`; `main` and `_self_test` are the shown callers.
- `omp-plugin/scripts/run_reaper.py`: exports `scan(repo, ttl, now)`, `reap(repo, registry, ttl, now, dry_run)`, `exercise(repo, registry)`, and `DEFAULT_TTL_SECONDS = 3600`. Its CLI provides `scan`, `reap`, `exercise`, and `--self-test`.
- `omp-plugin/scripts/run_record.py`: exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, constants `STATES`, `SELECTION_MODES`, `LEGAL_EDGES`, `RESUMABLE_STATES`, `ALLOWED_WRITERS`, and exceptions `RunRecordError`, `DuplicateRunError`, `IllegalTransitionError`. Its CLI provides `create|show|list|resumable|scan` and `--self-test`.
- `omp-plugin/scripts/run_resume.py`: exports `checkpoints_for(repo, run_id)`, `plan(repo, run_id, steps)`, `exercise(repo, registry)`, and `FIXTURE_STEPS`. Its CLI provides `plan`, `checkpoint`, `exercise`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/roadmap_crud.py`: mutations are dry-run by default and print a unified diff; `--write` and `--dry-run` together are a parser error. `_validate_phase_name` rejects empty names and any character in `_LINE_BOUNDARY_CHARS`. Missing roadmap file returns 1; `_InvalidPhaseName`, `_UnmodelledProgressRefused`, and `_DirRenameRefused` return 2; other `RoadmapError` returns 1. At entry and in `_sync_progress`, non-`list` commands refuse when raw Progress entries list phases with no `### Phase N:` heading. `remove_phase` and `rename_phase` refuse when `phase_artifact_dir` finds a matching directory containing a file whose uppercase name contains `PLAN` or `SUMMARY`. `plan_phase_dir_renames` refuses duplicate targets, pre-existing targets outside the plan, pre-existing temp names, and a `complete` phase with no source directory; `execute_phase_dir_renames` renames via `.{name}.renumber-tmp-{index}` intermediates and, on exception, rolls back via `_rollback_phase_dir_renames`, which raises if rollback makes no progress.
- `omp-plugin/scripts/run_graph.py`: `_records` skips files that fail reading, JSON parsing, presence of `run_id`/`status`, or `_validate_record`, recording `{path, error}` in `skipped`. Artefact evidence is digested with SHA-256 only when the resolved path is the repo root or inside it and is a file; otherwise `exists` is `False` and `digest` is `None`. Unknown `run_id` in `query_run` raises `runner.RunnerError`, mapped to exit 1 in `main`.
- `omp-plugin/scripts/run_reaper.py`: `_classify_file` labels a file `terminal`, `live`, `orphan`, or `unrecognised` based on record shape, membership in `runner.TERMINAL`/`runner.TRANSITIONS`, parseable last-transition timestamp, and age against `ttl`, where age uses the later of the last transition stamp and the newest bus event from `_heartbeats`. `reap` reclassifies each orphan immediately before collecting and records non-orphans under `skipped`; collection goes through `runner.transition(..., "failed", note=...)`, and `GateRefused`/`RunnerError` are recorded in `skipped` rather than propagated.
- `omp-plugin/scripts/run_record.py`: `create_run` requires `run_id`, `tool`, and `selection`, writes with mode `"x"`, and raises `DuplicateRunError` on `FileExistsError`. `_validate_record` enforces run-id pattern, non-empty tool, state in `STATES`, selection validation (including non-empty rationale for `autonomous`), and strips keys starting with `_`. `transition` permits only `planned->running` and `running->done|failed`; `done` requires `entry` and calls `_assert_completable`, which loads sibling `verdict_gate.py` by path and raises `RunRecordError` if the file, loader, or callable is missing or the gate returns `False`/`{"ok": False}`. `save_run` writes via a `.{run_id}.json.tmp` file plus `os.replace`.
- `omp-plugin/scripts/run_resume.py`: `plan` marks a step checkpointed only when a `run.checkpoint` event with that `step` appears in `checkpoints_for`; `resume_from` is the first step in the supplied list not in that set, and `ready_for_verifying` is true only when `runner.resume` reports `status == "running"` and `resume_from is None`.

## Connections

- `omp-plugin/scripts/roadmap_crud.py` uses only the standard library in the shown source; `subprocess`, `tempfile`, and `json` appear in `_self_test`.
- `omp-plugin/scripts/run_graph.py` inserts its own directory into `sys.path` and imports `lifecycle_fsm` and `runner`; it also uses `hashlib` for artefact digests.
- `omp-plugin/scripts/run_reaper.py` imports `lifecycle_events`, `runner`, and `tool_registry`, and loads the registry in `main` from `tool_registry.REGISTRY_REL` when `--registry` is not given.
- `omp-plugin/scripts/run_record.py` lazily imports `verdict_gate.py` from its own directory inside `_load_verdict_gate`; `scan_single_writer` scans `omp-plugin/scripts/*.py` and `tests/*.py` under the given root.
- `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`.

## Review notes

- For `omp-plugin/scripts/roadmap_crud.py`, check parse/render round-trip on existing files, Progress synchronisation after renumbering in `insert_phase`/`remove_phase`, directory-rename planning against slug drift and target collisions, and the exit-code mapping in `main` for each exception subclass.
- For `omp-plugin/scripts/run_graph.py`, check `_validate_record` against actual record shapes, node de-duplication by `id` in `_run_subgraph`/`build_graph`, and artefact path resolution for relative, absolute, and escaping refs.
- For `omp-plugin/scripts/run_reaper.py`, check TTL boundary (`age > ttl`), heartbeat versus transition timestamp precedence, reclassification between `scan` and `reap`, and that `unrecognised` files are never passed to `runner.transition`.
- For `omp-plugin/scripts/run_record.py`, check `_assert_completable` parameter-name mapping against the actual `verdict_gate.assert_completable` signature, atomic-save cleanup on `OSError`, and `scan_single_writer` marker-variable tracking.
- For `omp-plugin/scripts/run_resume.py`, check that `plan` passes through `runner.resume` fields unchanged, checkpoint ordering from `lifecycle_events.events_for`, and `exercise` verdict equality between control and resumed runs.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
