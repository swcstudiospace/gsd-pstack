<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/19)","sourcesHash":"46a79e23dd658cb8e57c0054a766862af6deb1292908f043d222e6a448b3959c","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (15/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase enforces subcommand dispatch and run state, computes session steering decisions, and resolves declarative skill chains for `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/runner.py`: CLI `dispatch`, `transition`, `resume`, `status`, and `--self-test` via `main()`/`run_cli()`. Programmatic entry points are `dispatch()`, `transition()`, `resume()`, `select_tool()`, `score_tool()`, `near_miss()`, `validate_verdict()`, `find_run()`, and `assert_state_path()`; `main()` calls `dispatch()`, `transition()`, and `resume()`.
- `omp-plugin/scripts/session_steer.py`: CLI `steer`, `from-stack`, `explain`, and `--self-test` via `main()`. Core functions are `steer()`, `plan_from_stack()`, `make_alternatives()`, `record()`, and `explain()`; `_run()` wires CLI inputs to `steer()` and optionally `record()`.
- `omp-plugin/scripts/skill_chains.py`: CLI `check`, `resolve`, `run`, and `--self-test` via `main()`. Core functions are `load()`, `validate()`, `check()`, `chosen_entries()`, `resolve()`, `run_chain()`, and `render_tool_refs()`; `main()` dispatches to `check()`, `resolve()`, or `run_chain()`.

## Contracts

- `omp-plugin/scripts/runner.py` allows only transitions in `TRANSITIONS`: `selected -> running/blocked/failed/parked-hitl`, `running -> verifying/blocked/failed/parked-hitl`, `verifying -> done/running/blocked/failed`, and `parked-hitl -> running/blocked/failed`; `done`, `blocked`, and `failed` are terminal. Unknown states, disallowed moves, and stale `expect_transitions` counts raise `RunnerError` or `GateRefused`.
- `omp-plugin/scripts/runner.py` refuses state paths outside `<​repo>/.gsd/` in `assert_state_path()`. Run IDs must fully match `[A-Za-z0-9][A-Za-z0-9._-]*`; records must have a known status, transition list, `tool`, and `run_id` matching their path. Initial records use `O_EXCL` creation; transitions hold a `<​run_id>.lock` flock from re-read to persistence and claim release.
- `omp-plugin/scripts/runner.py` completes a run only from `verifying` through the gated `done` path: `validate_verdict()` requires a declared leg, result `pass`, at least one named check, and exactly one evidence form per check — command with integer `exit_code` 0, or an artefact that exists under the repo. Failed validation leaves the record unchanged. Persisted strings pass through `clean_text()`/`_cleaned()`, except `_cleaned_verdict()` restores artefact paths unredacted.
- `omp-plugin/scripts/runner.py` selection gives explicit `--tool` and exact first-token names priority, then programme-shaped prompts park, then scored autonomous selection. Scores below `suite_route.CONFIDENCE_THRESHOLD` fall back to `workbook-select`; materially different rivals within `AMBIGUITY_MARGIN` park for HITL. Dry-run persists and logs nothing. Exit codes are `0` ok, `1` fallback, `2` usage/crash, `3` blocked/parked/gate refusal, and `4` complete.
- `omp-plugin/scripts/session_steer.py` validates policy ranges, plan unit IDs and bounds, result statuses and attempts, breaker states, and override actions before deciding. Failed units retry only within `max_retries` or by human retry, on a fresh worker slot except single-slot reuse; exhausted or parked units escalate. Session overrides for unknown units and pins to unknown tools produce `refused` decisions; resume cannot clear an open breaker.
- `omp-plugin/scripts/skill_chains.py` rejects unknown manifest/entry keys, missing required fields, duplicate IDs, unregistered subcommands, invalid invocation points, precedence ties, dangling or ambiguous skill references, non-pstack or missing workbooks, chain cycles, depth over `max_depth`, and `verification_participating` combined with `degrade`. `run_chain()` requires declared `goal`/`phase` inputs and non-empty `expected_output` fields per skill.

## Connections

- `omp-plugin/scripts/runner.py` imports `core_contract`, `fsio`, and `substrate_receipt`, and loads siblings `tool_registry`, `suite_route`, and `superpowers_overlay`; it lazily loads `continuum_adapter` when `CONTINUUM_MIRROR` is not `0`. Selection logs go through `suite_route.append_selection_log()`, and terminal transitions call `substrate_receipt.report()` after persistence.
- `omp-plugin/scripts/session_steer.py` loads `memory_fabric` for scope checks, publishing, and queries; `make_alternatives()` loads `suite_route` and `fanout_dispatch`; `plan_from_stack()` loads `workflow_stack`.
- `omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, loads `superpowers_overlay`, reads Superpowers/Cursor `SKILL.md` files under the repo, and reads declared pstack playbook files.

## Review notes

- For `omp-plugin/scripts/runner.py`, check any change to `TRANSITIONS`, claim/lock handling, `_claim_active()`/`_release_active()`, verdict evidence rules, redaction, or the artefact-path exception in `_cleaned_verdict()`. Verify refused completions and failed dispatch cleanup leave prior records and claims consistent.
- For `omp-plugin/scripts/session_steer.py`, check override precedence against halt, breaker, retry-budget, pool-slot, same-tool, and sequential-wave gates; confirm `record()` still skips `wait` decisions and clips recorded free text only after scrubbing.
- For `omp-plugin/scripts/skill_chains.py`, check precedence selection in `chosen_entries()`, chain expansion in `_expand()`, and failure mapping in `run_chain()`: it loads skills and builds a `workbook_call` record from the workbook file rather than executing workbook content itself.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
