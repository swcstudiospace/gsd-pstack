<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/19)","sourcesHash":"44456ac9c797d316f98e227b4abf972bfe453f3a72d65c76002f278ab57f5943","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (14/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides command-line and library tools for editing roadmap phases and for inspecting, expiring, recording, and resuming Core runs.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, and `main` expose commands `list|add|insert|remove|rename`, plus `--self-test`. `list` prints JSON; mutations print a unified diff or JSON.
- `omp-plugin/scripts/run_graph.py`: `build_graph`, `query_run`, and `main` expose `query <​run_id>`, `build`, and `--self-test`. Results contain nodes, edges, `phase_path`, and `verdict_provenance`.
- `omp-plugin/scripts/run_reaper.py`: `scan`, `reap`, `exercise`, and `main` expose `scan`, `reap [--ttl] [--dry-run]`, `exercise`, and `--self-test`. `DEFAULT_TTL_SECONDS` is 3600.
- `omp-plugin/scripts/run_record.py`: `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `run_path`, `scan_single_writer`, and `main` expose `create|show|list|resumable|scan`, plus `--self-test`.
- `omp-plugin/scripts/run_resume.py`: `checkpoints_for`, `plan`, `exercise`, and `main` expose `plan --run --steps`, `checkpoint --run --step`, `exercise`, and `--self-test`.

## Contracts

- In `omp-plugin/scripts/roadmap_crud.py`, phase names must be non-blank and contain no character split by `str.splitlines()`. `insert` accepts only `1..max_num+1`. Before non-`list` commands and before progress synchronisation, phases listed by the raw, case-tolerant progress scan but lacking `### Phase N:` headings cause exit 2. `remove` and `rename` raise `RoadmapError` when a matching phase directory contains a file whose uppercase name contains `PLAN` or `SUMMARY`.
- Mutations in `omp-plugin/scripts/roadmap_crud.py` are dry-run unless `--write` is given; `--write` with `--dry-run` is a parser error. On `--write`, directory renumbering is planned before mutation, refuses existing duplicate targets or temporary directories with exit 2, executes through temporary names, rolls back moved targets on failure, and rolls back directories if the roadmap write then fails.
- `omp-plugin/scripts/run_graph.py` validates transitions, selection, verdict, checks, and evidence shapes, placing unreadable or malformed records under `skipped`. Artefact evidence is resolved under the resolved repository root and SHA-256 digested only when the contained file exists; otherwise `exists` is false and `digest` is null.
- `omp-plugin/scripts/run_reaper.py` classifies files as `orphan`, `live`, `terminal`, or `unrecognised`. Age uses the later of the last parseable transition stamp and newest bus event for the run; `orphan` requires `age > ttl`. `reap` reclassifies immediately before calling `runner.transition(..., "failed", expect_transitions=seen)` and records mismatches under `skipped`.
- `omp-plugin/scripts/run_record.py` validates run IDs, tools, selections, states, verdict lists, and timestamps; autonomous selections require a rationale. `create_run` writes a `planned` record and converts `FileExistsError` from `os.link` into `DuplicateRunError`. Legal transitions are only `planned->running` and `running->done|failed`; `transition` changes memory only, while `save_run` validates, updates `updated_at`, strips `_`-prefixed keys, and writes through `fsio.atomic_write`. Completion requires an entry and a lazily loaded sibling gate; a missing or refusing gate raises `RunRecordError`.
- `omp-plugin/scripts/run_resume.py` marks a step done only from an observed `run.checkpoint` event, selects the first supplied step not in that set as `resume_from`, and sets `ready_for_verifying` only when status is `running` and no step remains.

## Connections

- `omp-plugin/scripts/run_graph.py` inserts its directory into `sys.path` and imports `runner` and `lifecycle_fsm`; run records come from `runner.assert_state_path(repo, Path(".gsd"))` globbing `*/runs/*.json`.
- `omp-plugin/scripts/run_reaper.py` depends on `lifecycle_events.read_events`, `runner` classification/transition helpers, and `tool_registry.load_registry` for the CLI `reap` command.
- `omp-plugin/scripts/run_record.py` depends on `fsio.atomic_write` and loads `verdict_gate.py` by file path only during completion; its records live under `.gsd/runs`, distinct from `runner.py` records.
- `omp-plugin/scripts/run_resume.py` depends on `runner.resume`, `lifecycle_events.events_for`/`record_checkpoint`/`drive_transition`, and `lifecycle_fsm` fixture data in `exercise`.
- `omp-plugin/scripts/roadmap_crud.py` uses only the standard library in the shown source and operates on `.planning/ROADMAP.md` and `.planning/phases/` by default.

## Review notes

- Check that renumbering in `omp-plugin/scripts/roadmap_crud.py` keeps phase numbers, progress entries, directory names, temporary-name collision checks, and rollback ordering consistent, especially chain renames.
- Check D-GUARD behaviour in `omp-plugin/scripts/roadmap_crud.py` for lowercase or irregular progress entries, documents not produced by `parse_roadmap`, and legitimately renumbered parsed documents.
- Check artefact containment, digest failure handling, and malformed-record skipping in `omp-plugin/scripts/run_graph.py`; check timestamp parsing and the scan-to-reap recheck in `omp-plugin/scripts/run_reaper.py`.
- Check gate-signature adaptation, exclusive creation, timestamp injection, and `_`-key stripping in `omp-plugin/scripts/run_record.py`; check duplicate checkpoint events and stale bus events in `omp-plugin/scripts/run_resume.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
