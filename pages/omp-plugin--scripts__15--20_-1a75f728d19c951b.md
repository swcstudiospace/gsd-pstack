<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/20)","sourcesHash":"bca965ca6925c037f7778dadc41ef87dbe7e49d5b017f1c71cc94606e6d1aa15","sourceSha":"e72af1b35d42c46f1bef724ca95ce71f3fdab841","sources":["omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_resume.py","omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py"]} -->
# omp-plugin/scripts (15/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module is the orchestration core for tool runs, covering run-record persistence, subcommand dispatch and state enforcement, checkpoint-granular resume, and session steering decisions.

## Interface

`omp-plugin/scripts/run_record.py` exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, exceptions `RunRecordError`/`DuplicateRunError`/`IllegalTransitionError`, and constants `STATES`, `LEGAL_EDGES`, `ALLOWED_WRITERS`; its CLI provides `create`, `show`, `list`, `resumable`, `scan`, and `--self-test`. `omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, `run_record_path`, `atomic_write_json`, `clean_text`, `run_cli`, and exception types `RunnerError`/`GateRefused`; its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`, with exit codes 0–4 distinguishing ok, fallback, usage, blocked/HITL, and complete. `omp-plugin/scripts/run_resume.py` exports `checkpoints_for`, `plan`, and `exercise`; its CLI provides `plan`, `checkpoint`, `exercise`, and `--self-test`, wrapping `main` via `runner.run_cli`. `omp-plugin/scripts/session_steer.py` exports `steer`, `normalise_policy`, `make_alternatives`, `record`, `plan_from_stack`, `explain`, and `SteerError`; its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`.

## Contracts

In `omp-plugin/scripts/run_record.py`, `create_run` requires `run_id`, `tool`, and `selection`, writes state `planned` exclusively via a staged file plus `os.link`, and raises `DuplicateRunError` on `FileExistsError`; `run_id` must match `[A-Za-z0-9][A-Za-z0-9._-]{0,80}` and not end in `.json`. `transition` permits only `planned->running` and `running->done|failed`, mutates in memory only, and requires a registry `entry` plus `verdict_gate.assert_completable` for `done`. `_validate_record` strips keys starting with `_`; autonomous selection requires a non-empty rationale. `save_run` validates, refreshes `updated_at`, and writes via `fsio.atomic_write`. `scan_single_writer` flags write-pattern lines targeting `.gsd/runs` in `omp-plugin/scripts/*.py` and `tests/*.py` except files in `ALLOWED_WRITERS`.

In `omp-plugin/scripts/runner.py`, `TRANSITIONS` allows `selected->running|blocked|failed|parked-hitl`, `running->verifying|blocked|failed|parked-hitl`, `verifying->done|running|blocked|failed`, and `parked-hitl->running|blocked|failed`; `done`/`blocked`/`failed` are terminal. `assert_state_path` refuses resolved paths outside `<​repo>/.gsd`. `dispatch` creates the record with `O_EXCL` before returning a work order, claims a per-tool active slot under `flock`, refuses when a live same-tool holder exists, and on exception after creation attempts a `failed` transition. `validate_verdict` requires a declared leg, `result == "pass"`, and at least one check whose evidence is exactly a command with integer `exit_code` 0 or an artefact existing under the repo. `transition` holds `<​run_id>.lock` from re-read to persist and claim release, and supports `expect_transitions` optimistic-concurrency refusal. Programme-shaped prompts and materially-different rivals within `AMBIGUITY_MARGIN` park for HITL; scores below `suite_route.CONFIDENCE_THRESHOLD` fall back to `workbook-select`; `dry_run` persists and logs nothing.

In `omp-plugin/scripts/run_resume.py`, `plan` counts a step as done only if a `run.checkpoint` event for it exists on the bus, sets `resume_from` to the first uncheckpointed step, and sets `ready_for_verifying` only when status is `running` and no step remains. In `omp-plugin/scripts/session_steer.py`, `steer` validates plan, results, overrides, breaker, and policy bounds (for example `max_retries` 0..5, `pool_size` 1..64), retries failed units only within budget or on human retry and assigns a fresh worker slot, escalates parked and exhausted units, halts on an open breaker, human halt, or failure-ratio threshold, and refuses `resume` while a breaker is open.

## Connections

`omp-plugin/scripts/run_record.py` depends on `fsio` for atomic writes and lazily loads sibling `verdict_gate.py` by path inside `transition`, registering it as `sys.modules["verdict_gate"]`. `omp-plugin/scripts/runner.py` loads siblings `tool_registry`, `suite_route`, and `superpowers_overlay` by path, and imports `core_contract`, `fsio`, and `substrate_receipt`; it lazily loads `continuum_adapter` only when the continuum plane is installed and mirroring is enabled. `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`. `omp-plugin/scripts/session_steer.py` loads `memory_fabric` by path, and lazily loads `suite_route`, `fanout_dispatch`, and `workflow_stack` inside `make_alternatives` and `plan_from_stack`.

## Review notes

Check that any new state or edge updates `LEGAL_EDGES`/`TRANSITIONS`, terminal sets, resume/owed mappings, and self-tests together. Verify new writers of `.gsd/runs` or `.gsd/<​tool>/runs/` either go through `save_run`/`_persist` or are added to the scan exemptions deliberately, and that `scan_single_writer` still catches marker-variable writes. Exercise the `done` paths with the gate present and absent, verdict evidence variants (bool `exit_code`, missing artefact, both evidence kinds), duplicate-create, claim contention, and `expect_transitions` races. For selection changes, test explicit, first-token, near-miss/strict, programme-park, ambiguity-park, fallback, and `dry_run` no-persist cases. For steering, test pool versus sequential blockers, single-slot fresh-worker reuse, override precedence, and breaker/ratio halt interactions.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_resume.py`
- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
