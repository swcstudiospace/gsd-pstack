<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/20)","sourcesHash":"2342cfb87ee36acaed1235b8323d501560c0cfb31edcb50928f670cc4de0a386","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/run_memory.py","omp-plugin/scripts/run_observability.py","omp-plugin/scripts/run_reaper.py","omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py"]} -->
# omp-plugin/scripts (15/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase stores run records and provides memory, observability, reaping, and resume support around finished or interrupted runs.

## Interface

`omp-plugin/scripts/run_record.py` exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, and errors `RunRecordError`, `DuplicateRunError`, `IllegalTransitionError`. Its CLI provides `create`, `show`, `list`, `resumable`, `scan`, and `--self-test`; callers use `create_run` before work and `save_run` for persistence.

`omp-plugin/scripts/run_memory.py` exports `outcome_entry`, `record_outcome`, `backfill`, `recall`, `uplift_packet`, `compare_uplift`, and `MemoryError`. Its CLI provides `record`, `backfill`, `recall`, `uplift`, `compare`, and `--self-test`.

`omp-plugin/scripts/run_observability.py` exports `health`, `costs`, and `query`, with CLI subcommands of the same names. `omp-plugin/scripts/run_reaper.py` exports `scan`, `reap`, and `exercise`, with CLI `scan`, `reap`, `exercise`, and `--self-test`. `omp-plugin/scripts/run_resume.py` exports `checkpoints_for`, `plan`, and `exercise`, with CLI `plan`, `checkpoint`, `exercise`, and `--self-test`.

## Contracts

`run_record.py` persists records under `.gsd/runs/<​run_id>.json`, distinct from `runner` records under `.gsd/<​tool>/runs/`. States are `planned`, `running`, `done`, `failed`; legal edges are only `planned->running` and `running->done|failed`. `create_run` writes exclusively via a staged file and hard link, raising `DuplicateRunError` if the file exists. `save_run` validates shape, strips `_`-prefixed keys, updates `updated_at`, and writes atomically. Invalid `run_id`, `tool`, `selection.mode`, verdict shape, or timestamps raise `RunRecordError`; autonomous selection requires a non-empty rationale. Transition to `done` requires a registry `entry` and lazily loads sibling `verdict_gate.py`; a missing or non-callable gate, a raised gate error, or a false/`ok: False` result raises `RunRecordError` before state changes. `scan_single_writer` flags write-pattern lines targeting `.gsd/runs` in `omp-plugin/scripts` and `tests`, exempting `run_record.py` and `verdict_gate.py`.

`run_memory.py` records only `done` or `failed` runs from `run_record.load_run`. `outcome_entry` requires string `run_id`, `tool`, and `state`. It publishes to scope `core-run-memory` through `memory_fabric.publish`, then offers the stored `data` to `substrate_client.degrade` using `RUN_MEMORY_TOOL` or default `memory_publish`; an invalid tool name raises `MemoryError`. A duplicate that is already acked returns `already-acked` without another push. If the substrate accepts while earlier entries remain pending, the entry is left queued rather than acked. `backfill` acks only a contiguous accepted prefix unless `skip_failed=True`, which acks past failures and reports them as `skipped`. `recall` requires a positive non-bool `limit` and filters `result` entries by tool and workbook. `uplift_packet` computes `packet_sha256` over only `brief` and `recalled_outcomes`, excluding the recall mode label.

`run_observability.py` never writes run state. `health` caps future last-activity stamps at `now`, marks terminal runs `terminal`, and marks non-terminal runs `stalled` when there is no activity, a future stamp, or a gap over `stall_after`; totals report `reconciled` as `runs == live + stalled + terminal`. `costs` compares attributed totals with `_raw_recount`, an independent re-read and recomputation, and reports `reconciled` as exact equality. `query` returns full records plus attribution and raises `ValueError` for invalid dates.

`run_reaper.py` classifies store files as `orphan`, `live`, `terminal`, or `unrecognised`; unreadable, misshapen, or timestamp-less non-terminal files are `unrecognised` and not written by `reap`. Before collecting an orphan, `reap` reclassifies it and calls `runner.transition(..., "failed", expect_transitions=seen)`; mismatches and transition errors are reported under `skipped`.

`run_resume.py` counts a step as done only if a `run.checkpoint` event with that `step` exists for the run. `plan` sets `resume_from` to the first step not checkpointed and `ready_for_verifying` only when status is `running` and no step remains.

## Connections

`run_memory.py` depends on `memory_fabric`, `run_record`, and `substrate_client`. `run_observability.py` depends on `lifecycle_events` and `runner`; timestamps use format `%Y-%m-%dT%H:%M:%SZ`. `run_reaper.py` depends on `lifecycle_events`, `runner`, and `tool_registry`, and writes only through `runner.transition`. `run_resume.py` depends on `lifecycle_events`, `lifecycle_fsm`, and `runner`, delegating state reporting to `runner.resume` and completion to `lifecycle_events.drive_transition`. `run_record.py` depends on `fsio` and loads `verdict_gate` by path at `done` time.

## Review notes

Check that changes preserve the split between `.gsd/runs` records and `.gsd/<​tool>/runs` records, keep `save_run` as the write path for the former, and do not bypass the `done` gate. For `run_memory.py`, verify duplicate handling, pending ordering, `skip_failed` reporting, and that substrate pushes use published stored data. For observability and reaping, verify stamp parsing, activity selection, skipped-file reporting, and that `run_reaper.py` reclassification and `expect_transitions` remain before any reap; note `_classify_file` uses the record's last listed transition, while `run_observability.py` sorts parsed stamps. For `run_resume.py`, verify checkpoint ordering, `resume_from`, and `ready_for_verifying` against `runner.resume` fields.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/run_memory.py`
- `omp-plugin/scripts/run_observability.py`
- `omp-plugin/scripts/run_reaper.py`
- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
