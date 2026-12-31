<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/21)","sourcesHash":"b2996289d84bc6a3fc17c6061f497bd69047c2b0777775e96f570015b792b75b","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_memory.py","omp-plugin/scripts/run_observability.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py"]} -->
# omp-plugin/scripts (15/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides CLI and library helpers for editing roadmap phases and for storing, querying, and acting on Core run records and run-derived memory.

## Interface

Within the given source, callers are each file's `main()` CLI dispatcher and `_self_test` fixtures; no other call sites are shown.

- `omp-plugin/scripts/roadmap_crud.py`: `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, `phase_artifact_dir`, and `main` with `list|add|insert|remove|rename`.
- `omp-plugin/scripts/run_dag.py`: `load_deps`, `declare`, `check`, and `main` with `declare|check`.
- `omp-plugin/scripts/run_graph.py`: `build_graph`, `query_run`, and `main` with `query|build`.
- `omp-plugin/scripts/run_memory.py`: `outcome_entry`, `record_outcome`, `backfill`, `recall`, `uplift_packet`, `compare_uplift`, and `main` with `record|backfill|recall|uplift|compare`.
- `omp-plugin/scripts/run_observability.py`: `health`, `costs`, `query`, and `main` with `health|costs|query`.
- `omp-plugin/scripts/run_reaper.py`: `scan`, `reap`, `exercise`, and `main` with `scan|reap|exercise`.
- `omp-plugin/scripts/run_record.py`: `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `run_path`, `scan_single_writer`, and `main` with `create|show|list|resumable|scan`.

## Contracts

- `roadmap_crud.py` mutates files only with `--write`; otherwise it prints a unified diff and any planned directory renames. `--write` with `--dry-run` is rejected by `argparse`. Invalid phase names, directory-rename refusals, and unmodelled Progress entries return exit 2; other `RoadmapError` failures return exit 1. `remove_phase` and `rename_phase` raise `RoadmapError` when `phase_artifact_dir` finds a matching directory containing a file whose uppercase name contains `PLAN` or `SUMMARY`. `insert_phase` rejects numbers outside `1..max+1`. On write, directory renames execute before the roadmap write; a roadmap `OSError` triggers `_rollback_phase_dir_renames`.
- `run_dag.py` `declare` replaces one run's dependency list, rejects self-dependency and any cycle found by `_reaches`, and performs load-check-save under `fsio.locked`. `check` returns `ready` only when every prerequisite state equals `done`; `failed` or a state outside `run_record.STATES` yields `blocked-failed`; a missing prerequisite record yields state `missing` and `waiting`.
- `run_graph.py` and `run_observability.py` collect unreadable or malformed records under `skipped` instead of aborting the whole read. `query_run` raises `runner.RunnerError` when no readable record matches. Artefact evidence is digested only when the resolved target is inside the resolved repo and is a file.
- `run_memory.py` `record_outcome` raises `MemoryError` unless the loaded record state is `done` or `failed`. `recall` raises `MemoryError` for a non-positive or non-integer limit. In `record_outcome` and `backfill`, an accepted entry is acked only when it does not follow earlier pending entries; `backfill` with `skip_failed=True` acks past failed entries and reports them under `skipped`.
- `run_observability.py` `health` caps a future last-activity stamp at `now`, classifies that run as `stalled`, and classifies a non-terminal run with no stamp as `stalled`. `costs` sets `reconciled` from equality between attributed totals and `_raw_recount`; `main` returns 1 when not reconciled.
- `run_reaper.py` `reap` skips files classified `live`, `terminal`, or `unrecognised`, re-classifies each orphan immediately before collecting, and calls `runner.transition(..., "failed", expect_transitions=seen)`; `GateRefused` and `RunnerError` move the entry to `skipped`.
- `run_record.py` `create_run` stages then hard-links the file and raises `DuplicateRunError` on `FileExistsError`. `transition` allows only `planned->running`, `running->done`, and `running->failed`; `done` requires `entry` and a lazily loaded `verdict_gate.assert_completable`. `transition` mutates memory only; `save_run` validates and writes through `fsio.atomic_write`.

## Connections

- `roadmap_crud.py` reads and writes `.planning/ROADMAP.md` by default and renames directories under `.planning/phases/`; it imports only the standard library.
- `run_dag.py` stores declarations in `<​state-dir>/run-deps.json`, reads records through `run_record.list_runs`, and writes through `fsio.atomic_write` and `fsio.locked`.
- `run_graph.py` and `run_observability.py` read `.gsd/<​tool>/runs/*.json` via `runner.assert_state_path`; `run_observability.py` also reads `run.checkpoint` events via `lifecycle_events.read_events`.
- `run_memory.py` depends on `run_record`, `memory_fabric` with scope `core-run-memory`, and `substrate_client`; the substrate tool name comes from `RUN_MEMORY_TOOL` or defaults to `memory_publish`.
- `run_reaper.py` depends on `runner`, `lifecycle_events`, and `tool_registry`.
- `run_record.py` stores records under `.gsd/runs` by default, depends on `fsio`, and loads `verdict_gate.py` from its own directory at `done` time.

## Review notes

- Check `parse_roadmap`/`render_roadmap` round-tripping, Progress synchronisation in `_sync_progress`, and the parse-time `unmodelled_progress_nums` snapshot against renumbering in `insert_phase` and `remove_phase`.
- Check directory-rename planning against execution: `phase_dir_temp_name` must match in both, targets and temp names must be collision-checked, and rollback must handle chains.
- Check stamp handling differences: `run_observability.py` sorts parsed stamps, while `run_reaper.py` uses `record["transitions"][-1]` plus heartbeat maxima.
- Check `run_memory.py` ack ordering whenever `record_outcome`, `backfill`, or `memory_fabric.ack` changes, including the `skip_failed` path.
- Check `run_record.py` `_assert_completable` argument mapping when `verdict_gate.assert_completable` changes signature, and `scan_single_writer` coverage when write APIs change.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_memory.py`
- `omp-plugin/scripts/run_observability.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
