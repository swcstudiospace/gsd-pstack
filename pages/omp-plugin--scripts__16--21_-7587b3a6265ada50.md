<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/21)","sourcesHash":"82d9ba969a25adfcbf3cd868afd0f93961747011e3909ef1f3abdc2e73c0a8be","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/run_replay.py","omp-plugin/scripts/run_resume.py","omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py"]} -->
# omp-plugin/scripts (16/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the command-line and library tooling for dispatching, recording, replaying, resuming, and steering Core runs.

## Interface

- `omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `find_run`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `run_record_path`, `clean_text`, `self_test`, `main`, and `run_cli`, plus `RunnerError` and `GateRefused`; its CLI offers `dispatch`, `transition`, `resume`, and `status` subcommands.
- `omp-plugin/scripts/run_replay.py` exports `ReplayError`, `seams_for`, `seal`, `replay`, `self_test`, and `main` via `__all__`; its CLI accepts `--seal`, `--replay`, `--runs-dir`, and `--self-test`.
- `omp-plugin/scripts/run_resume.py` exports `checkpoints_for`, `plan`, `exercise`, and `main`; its CLI offers `plan`, `checkpoint`, and `exercise` subcommands. `plan` is built on `runner.resume`, and `exercise` drives runs through `runner.dispatch` and `runner.find_run`.
- `omp-plugin/scripts/session_steer.py` exports `SteerError`, `normalise_policy`, `steer`, `make_alternatives`, `record`, `plan_from_stack`, `explain`, `self_test`, and `main`; its CLI offers `steer`, `from-stack`, and `explain` subcommands.

## Contracts

- In `omp-plugin/scripts/run_replay.py`, `seams_for` builds a creation seam, one seam per transition, and a terminal seam, each digested with SHA-256 over canonical JSON with the previous digest included. `seal` accepts only records whose state is `done` or `failed`, refuses to overwrite a malformed manifest, refuses re-sealing when the final digest differs from the manifest or the seal log, and appends a hash-chained line to `replay-seals.jsonl`. `replay` requires a manifest entry and a matching seal-log anchor; `identical` is true only when every seam digest matches, the recorded state matches, and the anchor matches both the manifest and the recomputed final digest. `main` returns 0, 1, or 2 for success, failure, and usage errors.
- In `omp-plugin/scripts/runner.py`, `assert_state_path` refuses paths resolving outside `<​repo>/.gsd/`. Run ids must match `RUN_ID_RE`, and `find_run` requires an exact filename match and rejects duplicate, corrupt, or path-mismatched records. `TRANSITIONS` defines allowed state moves, with `done`, `blocked`, and `failed` terminal. `transition` holds the record lock from re-read to claim release and optionally refuses when `expect_transitions` no longer matches. A `done` transition requires `validate_verdict` to pass: the leg must be declared by the tool, the result must be `pass`, and every check must carry exactly one evidence form, either a command with integer `exit_code` 0 or an artefact that exists under the repo. `dispatch` creates the record with `O_EXCL` before claiming the per-tool active slot under flock, parks ambiguous or programme-shaped selections, and falls back to `workbook-select` below the confidence threshold. Persisted strings pass through `clean_text`/`_cleaned`, except a validated verdict's artefact path which is kept as given after UTF-8 replacement.
- In `omp-plugin/scripts/run_resume.py`, `checkpoints_for` returns steps only from bus events of type `run.checkpoint` with a step value, in bus order. `plan` sets `resume_from` to the first step not checkpointed and sets `ready_for_verifying` only when the runner reports `running` and no step remains.
- In `omp-plugin/scripts/session_steer.py`, `steer` validates policy bounds, plan shape, unit ids, duplicate units, results, overrides, and breaker state, raising `SteerError` on violations. Failed units retry only within `max_retries` or by human override, parked units escalate, sequential plans gate on earlier waves, pool plans gate on same-tool predecessors and free slots, and an open breaker or failure-ratio halt blocks new starts. `main` maps session verdicts to exit codes through `EXIT`.

## Connections

- `omp-plugin/scripts/run_replay.py` imports `run_record` from the same directory and uses only the standard library otherwise.
- `omp-plugin/scripts/run_resume.py` imports `lifecycle_events`, `lifecycle_fsm`, and `runner`.
- `omp-plugin/scripts/runner.py` imports `core_contract`, `fsio`, and `substrate_receipt`, loads `tool_registry`, `suite_route`, and `superpowers_overlay` as siblings, and lazily loads `continuum_adapter` when the mirror is enabled and a continuum package is present.
- `omp-plugin/scripts/session_steer.py` loads `memory_fabric` as a sibling, and loads `suite_route`, `fanout_dispatch`, and `workflow_stack` inside its helper functions.

## Review notes

- When changing `omp-plugin/scripts/run_replay.py`, check seam ordering, the fields folded into each seam (including `signature` in the terminal seam when present), manifest write atomicity, and that both manifest and seal-log anchors stay required for an identical replay.
- When changing `omp-plugin/scripts/runner.py`, check that `TRANSITIONS`, the `resume` owed-message mapping, and `_record_problem` stay consistent; that verdict validation, redaction exceptions, lock handling, and the active-claim release on terminal states stay aligned; and that exit codes still distinguish fallback, blocked, usage, and complete outcomes.
- When changing `omp-plugin/scripts/run_resume.py`, check that checkpoint progress is derived only from recorded bus events and that `resume_from` follows the caller-supplied step order.
- When changing `omp-plugin/scripts/session_steer.py`, check decision ordering and determinism, fresh-worker selection in single-slot pools, override handling for unknown units and refused pins, and that `record` still clips and scrubs free text before publishing to the fabric.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/run_replay.py`
- `omp-plugin/scripts/run_resume.py`
- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
