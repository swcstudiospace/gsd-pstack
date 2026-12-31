<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/20)","sourcesHash":"b2996289d84bc6a3fc17c6061f497bd69047c2b0777775e96f570015b792b75b","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/roadmap_crud.py","omp-plugin/scripts/run_dag.py","omp-plugin/scripts/run_graph.py","omp-plugin/scripts/run_memory.py","omp-plugin/scripts/run_observability.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py"]} -->
# omp-plugin/scripts (14/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts parse and edit ROADMAP phases and create, schedule, inspect, recall, observe, and reap Core tool-run records.

## Interface

- `omp-plugin/scripts/roadmap_crud.py`: CLI `list|add|insert|remove|rename` and `--self-test`; exported `parse_roadmap`, `render_roadmap`, `to_model`, `slugify`, `add_phase`, `insert_phase`, `remove_phase`, `rename_phase`, `phase_artifact_dir`, `plan_phase_dir_renames`, `execute_phase_dir_renames`, `phase_dir_temp_name`, and `main`, called by its CLI and self-test.
- `omp-plugin/scripts/run_dag.py`: CLI `declare|check`; exported `load_deps`, `declare`, `check`, and `DagError`, called by `main` and `_self_test`.
- `omp-plugin/scripts/run_graph.py`: CLI `query|build`; exported `build_graph` and `query_run`, called by `main` and `_self_test`.
- `omp-plugin/scripts/run_memory.py`: CLI `record|backfill|recall|uplift|compare`; exported `outcome_entry`, `record_outcome`, `backfill`, `recall`, `uplift_packet`, and `compare_uplift`, called by `main` and `_self_test`.
- `omp-plugin/scripts/run_observability.py`: CLI `health|costs|query`; exported `health`, `costs`, and `query`, called by `main` and `_self_test`.
- `omp-plugin/scripts/run_reaper.py`: CLI `scan|reap|exercise`; exported `scan`, `reap`, and `exercise`, called by `main` and `_self_test`.
- `omp-plugin/scripts/run_record.py`: CLI `create|show|list|resumable|scan`; exported `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, `RunRecordError`, `DuplicateRunError`, and `IllegalTransitionError`, called by its CLI, self-test, `omp-plugin/scripts/run_dag.py`, and `omp-plugin/scripts/run_memory.py`.

## Contracts

- `omp-plugin/scripts/roadmap_crud.py` defaults mutations to a unified diff; `--write` and `--dry-run` together are rejected. It rejects empty phase names and names containing any `str.splitlines()` boundary character, unknown milestones or phases, out-of-range inserts, and `remove`/`rename` where `phase_artifact_dir` finds `PLAN` or `SUMMARY` in a matching directory. `_sync_progress` and `main` refuse when Progress lists numbers with no `### Phase N:` heading. Directory renames are planned before mutation, use `.{name}.renumber-tmp-{index}` intermediates, refuse existing targets, duplicate targets, existing temporaries, or missing sources, roll back moved directories on failure, and roll back directories if the ROADMAP write fails. Exit codes shown are `0`, `1` for missing ROADMAP or general `RoadmapError`, and `2` for `_DirRenameRefused`, `_UnmodelledProgressRefused`, and `_InvalidPhaseName`.
- `omp-plugin/scripts/run_dag.py` stores declarations only in `run-deps.json` beside the state directory. `declare` replaces one run's sorted unique prerequisites, holds `fsio.locked` across load-check-save, and raises `DagError` for self-dependency or any cycle found by `_reaches`. `check` returns `ready` only when every prerequisite state is `done`; `failed` or an unlisted state gives `blocked-failed`, other unsatisfied or `missing` gives `waiting`, and a run absent from both records and declarations gives `unknown-run`.
- `omp-plugin/scripts/run_graph.py` validates record `transitions`, `selection`, `verdict`, `checks`, and `evidence` shapes; unreadable or malformed records are collected in `skipped`. Artefact evidence is resolved under the resolved repo root, and `sha256` is set only when that file exists.
- `omp-plugin/scripts/run_memory.py` records only `done` or `failed` runs, validates `RUN_MEMORY_TOOL` against `_TOOL_RE`, and leaves unacknowledged fabric entries pending. `backfill` acknowledges only a contiguous accepted prefix unless `skip_failed` is set, in which case failed entries are acknowledged, listed in `skipped`, and not delivered. `recall` requires a positive non-bool integer limit. The `uplift_packet` digest covers brief plus recalled outcomes, excluding the recall mode label.
- `omp-plugin/scripts/run_observability.py` reports `health` totals with `reconciled` comparing `runs` to live plus stalled plus terminal. Runs with no activity stamp or a future stamp capped to `now` are reported `stalled`. `costs` sets `reconciled` by equality between attributed totals and `_raw_recount`. `query` raises `ValueError` for unparseable date bounds.
- `omp-plugin/scripts/run_reaper.py` classifies files as `orphan`, `live`, `terminal`, or `unrecognised`; files failing JSON parsing, `runner._record_problem`, or timestamp parsing are `unrecognised`. `reap` reclassifies each orphan immediately before calling `runner.transition(..., "failed", expect_transitions=seen)` and records failures under `skipped`.
- `omp-plugin/scripts/run_record.py` validates `run_id`, tool, selection mode, autonomous rationale, states, verdict list shape, and timestamps. `create_run` stages then hard-links the file and raises `DuplicateRunError` on `FileExistsError`. `transition` allows only `planned->running`, `running->done`, and `running->failed`; `done` requires `entry` and a lazily loaded `verdict_gate.assert_completable`. `save_run` validates, updates `updated_at`, strips `_`-prefixed keys from the persisted copy, and writes through `fsio.atomic_write`.

## Connections

- `omp-plugin/scripts/roadmap_crud.py` uses only the standard library and filesystem paths `.planning/ROADMAP.md` and `.planning/phases/` by default.
- `omp-plugin/scripts/run_dag.py` imports `fsio` and `run_record`; it reads run records through `run_record.list_runs`.
- `omp-plugin/scripts/run_graph.py` imports `lifecycle_fsm` and `runner`, and enumerates `.gsd/*/runs/*.json` through `runner.assert_state_path`.
- `omp-plugin/scripts/run_memory.py` imports `memory_fabric`, `run_record`, and `substrate_client`, using scope `core-run-memory`.
- `omp-plugin/scripts/run_observability.py` and `omp-plugin/scripts/run_reaper.py` import `lifecycle_events` and `runner`; `omp-plugin/scripts/run_reaper.py` also imports `tool_registry` for the CLI registry path.
- `omp-plugin/scripts/run_record.py` imports `fsio` and loads sibling `verdict_gate.py` by path only when transitioning to `done`.

## Review notes

- For `omp-plugin/scripts/roadmap_crud.py`, check renumbering updates phase numbers, Progress entries, and planned directory renames together, including chains, collisions, rollback passes, and D-GUARD raw Progress scanning.
- For `omp-plugin/scripts/run_dag.py`, check cycle detection against the trial graph and that `declare` never writes outside the locked deps file.
- For `omp-plugin/scripts/run_memory.py`, check monotone acknowledgement: a later accepted entry must not acknowledge earlier pending entries, and `skip_failed` must remain explicit and reported.
- For `omp-plugin/scripts/run_record.py`, check parameter-name adaptation in `_assert_completable`, exclusive creation, and that non-allowed writers targeting `.gsd/runs` are flagged by `scan_single_writer`.
- For `omp-plugin/scripts/run_graph.py`, `omp-plugin/scripts/run_observability.py`, and `omp-plugin/scripts/run_reaper.py`, check skipped-record reporting, path containment, timestamp ordering, and that classification uses both record transitions and lifecycle-bus events.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/roadmap_crud.py`
- `omp-plugin/scripts/run_dag.py`
- `omp-plugin/scripts/run_graph.py`
- `omp-plugin/scripts/run_memory.py`
- `omp-plugin/scripts/run_observability.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
