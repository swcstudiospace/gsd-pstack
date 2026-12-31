<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/20)","sourcesHash":"9bb71271a020bb4999345aa2607b351da520ba14b8fcf2932439e2377f16b2cf","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/run_resume.py","omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py"]} -->
# omp-plugin/scripts (15/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase records, resumes, and steers long-running tool sessions under `omp-plugin/scripts/`, enforcing run state and producing explainable next-step decisions.

## Interface (exported names and what calls them)

In `omp-plugin/scripts/run_resume.py`, `checkpoints_for(repo, run_id)` and `plan(repo, run_id, steps)` are called by the `plan` subcommand in `main(argv)` and by `exercise(repo, registry)`; `exercise` is called by `_self_test()` and the `exercise` subcommand. The `checkpoint` subcommand in `main` calls `lifecycle_events.record_checkpoint` directly. `FIXTURE_STEPS` is the ordered step list used only by `exercise` and `_self_test`.

In `omp-plugin/scripts/runner.py`, `dispatch`, `transition`, `resume`, `find_run`, `score_tool`, `select_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `run_record_path`, `atomic_write_json`, `clean_text`, and `run_cli` are the callable surface. `main(argv)` wires them to the `dispatch`/`transition`/`resume`/`status` subcommands; `run_resume.py` imports `runner.resume`, `runner.dispatch`, `runner.find_run`, `runner.RunnerError`, `runner._fixture_registry`, and `runner.run_cli`. `resume` and `status` in `main` both call `resume(repo, run_id)`.

In `omp-plugin/scripts/session_steer.py`, `steer(plan, results, scope=...)` is the central function, called by `_run` for the `steer` and `from-stack` subcommands and directly by `self_test()`. `normalise_policy`, `make_alternatives`, `record`, `plan_from_stack`, and `explain` are called by `_run`, `main(argv)`, or each other; `explain` backs the `explain` subcommand.

## Contracts (invariants and failure behaviour the code enforces)

In `omp-plugin/scripts/run_resume.py`, `plan` marks a step checkpointed only when a `run.checkpoint` event with that `step` appears in `checkpoints_for`; `resume_from` is the first step in the caller-supplied order absent from that set, or `None`. `ready_for_verifying` is true only when `runner.resume` reports `status == "running"` and `resume_from is None`. `main` returns 1 on `runner.RunnerError` and 2 on `OSError`/`ValueError` for `plan` and `checkpoint`; no-argument invocation prints help and returns 2.

In `omp-plugin/scripts/runner.py`, `TRANSITIONS` defines allowed moves and `TERMINAL = ("done", "blocked", "failed")`; `transition` raises `RunnerError` for an unknown state or run id, and `GateRefused` for a disallowed move, a stale `expect_transitions` count, or a `done` transition failing `validate_verdict`. `validate_verdict` requires a declared leg, `result == "pass"`, at least one named check, and exactly one of command evidence with integer `exit_code == 0` or an artefact path existing under the repo. `find_run` requires `RUN_ID_RE.fullmatch`, exactly one matching record file, a parseable object with known `status`, a `transitions` list of objects, and `run_id`/`tool` matching its path. `assert_state_path` raises `GateRefused` when a resolved path is outside `<​repo>/.gsd/`. `find_run` and `_record_problem` reject records failing those checks. Exit constants are `EXIT_OK=0`, `EXIT_FALLBACK=1`, `EXIT_USAGE=2`, `EXIT_BLOCKED=3`, `EXIT_COMPLETE=4`; `run_cli` maps any exception from the wrapped entry point to `EXIT_USAGE`.

In `omp-plugin/scripts/session_steer.py`, `normalise_policy`, `_check_breaker`, `_check_plan`, `_check_results`, and `_check_overrides` raise `SteerError` on unknown keys, out-of-range values, duplicate or malformed unit ids, unknown result units, and invalid override shapes. `steer` classifies each unit into a state before emitting decisions sorted by `(unit is None, unit, action)`; a `resume` override against an open breaker emits a `refused` decision and the session verdict stays `halt`. `EXIT` maps `continue`/`done` to 0, `await-human` to 1, and `halt` to 3; `main` returns 2 on `OSError`/`ValueError`/`SteerError`/`fabric.FabricError`.

## Connections (what it depends on)

`omp-plugin/scripts/run_resume.py` inserts its own directory into `sys.path` and imports `lifecycle_events`, `lifecycle_fsm`, and `runner`; it reads `lifecycle_fsm.FIXTURE_VERDICT` and the playbook path `plugins/pstack/skills/poteto-mode/playbooks/fix.md` in its fixtures.

`omp-plugin/scripts/runner.py` imports `core_contract`, `fsio`, and `substrate_receipt`, and loads `tool_registry`, `suite_route`, and `superpowers_overlay` as siblings via `_load_sibling`. It conditionally loads `continuum_adapter` inside `dispatch`, `transition`, and `resume` only when the continuum package file exists, and calls `suite_route.append_selection_log`, `suite_route.entry_hits`, `suite_route.cue_head`, and `superpowers_overlay.load`/`skills_for`.

`omp-plugin/scripts/session_steer.py` loads `memory_fabric` as `fabric`, and loads `suite_route`, `fanout_dispatch`, and `workflow_stack` inside `make_alternatives` and `plan_from_stack`; it accesses `fanout.tool_registry.tools_by_name` and `fabric.publish`/`query`/`_scope`/`clean_text`.

## Review notes (what to check when it changes)

When `TRANSITIONS` or `TERMINAL` in `omp-plugin/scripts/runner.py` changes, check the keyed `owed` dict in `resume`, `_holder_info`, and `run_resume.plan`'s `ready_for_verifying` logic, since they index or compare against status strings directly. When `validate_verdict` or `_cleaned_verdict` changes, check that artefact paths in `_cleaned_verdict` are restored from the original verdict after `_cleaned`, and that `type(...) is not int` still excludes boolean `exit_code` values.

In `omp-plugin/scripts/run_resume.py`, check any change to event filtering in `checkpoints_for`: `plan` builds `done_set` from it, so duplicate or reordered bus events change `checkpoints_recorded` but not `resume_from`. In `omp-plugin/scripts/session_steer.py`, check changes to `_blocker`, `_fresh_worker`, and the `slots` accounting in `steer` together, since `proceed`/`retry`/`hold` decisions and the `start` list all depend on them, and check `_compact`/`_clip` when `record` changes because evidence and override text are truncated there before `fabric.publish`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/run_resume.py`
- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
