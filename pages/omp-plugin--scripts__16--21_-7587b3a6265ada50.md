<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/21)","sourcesHash":"898f571e071112a5b1c1455bcc3e9f986055c2294d39269c6136bd5e9b420537","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/run_record.py","omp-plugin/scripts/run_replay.py","omp-plugin/scripts/run_resume.py","omp-plugin/scripts/runner.py"]} -->
# omp-plugin/scripts (16/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase records, gates, replays, and resumes `/gsd-poteto` tool runs under `.gsd/`.

## Interface

- `omp-plugin/scripts/run_record.py` exports `create_run`, `load_run`, `save_run`, `transition`, `list_runs`, `find_resumable`, `scan_single_writer`, `run_path`, and errors `RunRecordError`, `DuplicateRunError`, `IllegalTransitionError`; its CLI provides `create`, `show`, `list`, `resumable`, `scan`, and `--self-test`.
- `omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, `run_record_path`, `clean_text`, `run_cli`, and errors `RunnerError` and `GateRefused`; its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`.
- `omp-plugin/scripts/run_replay.py` exports `ReplayError`, `seams_for`, `seal`, `replay`, `self_test`, and `main`; its CLI seals or replays one run from `--runs-dir`.
- `omp-plugin/scripts/run_resume.py` exports `checkpoints_for`, `plan`, and `exercise`; its CLI provides `plan`, `checkpoint`, and `exercise`.
- `omp-plugin/scripts/run_replay.py` calls `run_record.load_run` and `save_run`; `omp-plugin/scripts/run_resume.py` calls `runner.resume`, `runner.dispatch`, and `runner.find_run`.

## Contracts

- In `omp-plugin/scripts/run_record.py`, states are `planned`, `running`, `done`, and `failed`; only `planned -> running -> done|failed` edges are accepted. `create_run` requires `run_id`, `tool`, and `selection`, validates the run-id pattern and selection mode, requires a rationale for `autonomous`, and raises `DuplicateRunError` when the target file already exists. `transition(..., "done")` requires a registry `entry` and a passing gate call, and mutates only the in-memory record. `save_run` validates, strips keys starting with `_`, refreshes `updated_at`, and persists through `fsio.atomic_write`.
- In `omp-plugin/scripts/runner.py`, states are `selected`, `running`, `verifying`, `done`, `blocked`, `failed`, and `parked-hitl`; terminal states are `done`, `blocked`, and `failed`. `transition` to `done` requires a verdict whose leg is declared for the tool, whose `result` is `pass`, and whose checks each carry exactly one evidence form: a command with integer `exit_code` 0 or an artefact path existing under the repo. Refused transitions leave the record unchanged in the shown code paths.
- `omp-plugin/scripts/runner.py` writes run records only under `.gsd/<​tool>/runs/` through `assert_state_path`, creates records with `O_EXCL`, holds a per-run `.lock` flock during `transition`, and refuses a second non-terminal run for the same tool through a per-tool active claim.
- In `omp-plugin/scripts/run_replay.py`, `seal` accepts only `done` or `failed` records, refuses to overwrite a malformed manifest, and refuses to re-seal a run whose final digest differs from the manifest or seal-log anchor. `replay` reports `first_divergence`, and `identical` is true only when all seam digests match, the terminal state matches, and the seal-log anchor matches.
- In `omp-plugin/scripts/run_resume.py`, a step is marked checkpointed only when a `run.checkpoint` event with that `step` is returned for the run; `resume_from` is the first listed step not checkpointed, and `ready_for_verifying` requires status `running` with no step remaining.

## Connections

- `omp-plugin/scripts/run_record.py` depends on `fsio` and lazily loads sibling `verdict_gate.py` by path for `done` transitions.
- `omp-plugin/scripts/runner.py` depends on `core_contract`, `fsio`, and `substrate_receipt`, loads `tool_registry`, `suite_route`, and `superpowers_overlay` as siblings, and lazily loads `continuum_adapter` when the continuum package check passes and `CONTINUUM_MIRROR` is not `0`.
- `omp-plugin/scripts/run_replay.py` depends only on `run_record` from this set, plus the record store directory holding `replay-manifest.json` and `replay-seals.jsonl`.
- `omp-plugin/scripts/run_resume.py` depends on `lifecycle_events`, `lifecycle_fsm`, and `runner`.

## Review notes

- Check changes to state tables, verdict validation, and `save_run`/`_persist` together: `omp-plugin/scripts/run_record.py` and `omp-plugin/scripts/runner.py` keep separate record domains and separate state sets.
- Check any new write to `.gsd/runs` against `ALLOWED_WRITERS` and `scan_single_writer` in `omp-plugin/scripts/run_record.py`, and any new state path in `omp-plugin/scripts/runner.py` against `assert_state_path`.
- Check digest inputs in `seams_for`, manifest shape checks, and seal-log chain checks together when changing record fields used by `omp-plugin/scripts/run_replay.py`.
- Check selection scoring, ambiguity parking, programme-marker parking, and near-miss handling together when changing dispatch behaviour in `omp-plugin/scripts/runner.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/run_record.py`
- `omp-plugin/scripts/run_replay.py`
- `omp-plugin/scripts/run_resume.py`
- `omp-plugin/scripts/runner.py`
