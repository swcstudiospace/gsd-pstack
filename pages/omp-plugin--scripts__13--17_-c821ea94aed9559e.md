<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/17)","sourcesHash":"763ed3f7d9a7004b8b967213512781e8cb5f8878bf528e2afdd2bcc462d2e768","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (13/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides dispatch, run-state enforcement, session steering, and skill-chain resolution for the `/gsd-poteto` tool suite in `omp-plugin/scripts/`.

## Interface

`omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, `clean_text`, `self_test`, `main`, and `run_cli`. Its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`; `main` loads the registry and calls those functions. `dispatch` returns an exit code and a work order, parked HITL payload, dry-run preview, or concurrency refusal.

`omp-plugin/scripts/session_steer.py` exports `steer`, `plan_from_stack`, `make_alternatives`, `record`, `explain`, `normalise_policy`, `self_test`, and `main`. Its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`.

`omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, `render_tool_refs`, and `main`. Its CLI provides `check`, `resolve`, `run`, and `--self-test`, emitting structured JSON to stdout.

## Contracts

In `omp-plugin/scripts/runner.py`, run states follow `TRANSITIONS`: `selected -> running -> verifying -> done`, with `blocked`, `failed`, and `parked-hitl` reachable as listed; `done`, `blocked`, and `failed` are terminal. `transition` rejects unknown states, disallowed moves, stale `expect_transitions`, and `done` without a passing verdict. `validate_verdict` requires the declared leg, `result == "pass"`, at least one named check, and exactly one evidence form: command with integer `exit_code == 0` or an existing artefact inside the repo. `assert_state_path` refuses resolved paths outside `<​repo>/.gsd/`. Dispatch parks ambiguous materially different rivals within `AMBIGUITY_MARGIN = 1`, parks programme-shaped prompts meeting the marker threshold, falls back to `workbook-select` below `suite_route.CONFIDENCE_THRESHOLD`, and refuses a second non-terminal run for the same tool. Persisted strings pass through `clean_text`; verdict artefact paths are restored after cleaning in `_cleaned_verdict`.

In `omp-plugin/scripts/session_steer.py`, `steer` validates scope, policy ranges, plan units, results, overrides, and breaker state before deciding. Failed units retry on a fresh worker within `max_retries`, then escalate; parked units escalate; pool and sequential modes apply different predecessor blockers. Exit mapping is `continue`/`done: 0`, `await-human: 1`, `halt: 3`, with usage errors as `2`.

In `omp-plugin/scripts/skill_chains.py`, `validate` returns findings for unknown keys, missing fields, duplicate ids, bad precedence, unresolved skills or workbooks, precedence ties, chain cycles, excess depth, and `verification_participating` combined with `degrade`. `run_chain` returns exits `0`–`6` for success, findings, usage, skill, workbook, verification, and chain failures; degraded non-verification entries produce `partial`.

## Connections

`omp-plugin/scripts/runner.py` imports `core_contract` and `fsio`, loads `tool_registry`, `suite_route`, and `superpowers_overlay` as siblings, and writes records under `.gsd/<​tool>/runs/`, claims in `active.json`, and selections via `suite_route.append_selection_log`.

`omp-plugin/scripts/session_steer.py` loads `memory_fabric`; its CLI and helpers also load `fanout_dispatch`, `suite_route`, and `workflow_stack`. `record` publishes non-`wait` decisions through `fabric.publish`.

`omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, loads `superpowers_overlay`, resolves `superpowers:` and `cursor:` skill files, and reads pstack workbook files under `plugins/pstack/`.

## Review notes

Check changes to `TRANSITIONS`, the verdict evidence rules, artefact-path redaction exception, flock/claim ordering, and the single `+5` bare-name scoring in `score_tool` in `omp-plugin/scripts/runner.py`.

Check policy bounds, override precedence, worker-slot accounting, `_fresh_worker`, and `_blocker` wave/tool semantics in `omp-plugin/scripts/session_steer.py`.

Check precedence selection, chain expansion depth, `expected_output` emptiness tests, failure-policy mapping, and workbook emptiness handling in `omp-plugin/scripts/skill_chains.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
