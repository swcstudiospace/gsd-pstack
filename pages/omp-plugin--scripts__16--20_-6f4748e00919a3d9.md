<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/20)","sourcesHash":"2cdf636977b09e31ebcaaa9037bbb288b11b1e44e03f7793fa8ea867b3b1dc99","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (16/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides the dispatch, session-steering, and skill-chain enforcement tools for `/gsd-poteto` subcommands.

## Interface

`omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, `clean_text`, `self_test`, `main`, and `run_cli`; its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`, returning exit codes 0–4 for success, fallback, usage error, blocked or refused, and completion.

`omp-plugin/scripts/session_steer.py` exports `steer`, `normalise_policy`, `make_alternatives`, `record`, `plan_from_stack`, `explain`, `self_test`, and `main`; its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`.

`omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, `render_tool_refs`, and `main`; its CLI provides `check`, `resolve`, `run`, and `--self-test`, returning exit codes 0–6 distinguishing findings, usage, skill, workbook, verification, and chain failures.

## Contracts

In `omp-plugin/scripts/runner.py`, run states follow `selected -> running -> verifying -> done`, with `blocked`, `failed`, and `parked-hitl` reachable only as listed in `TRANSITIONS`; `done`, `blocked`, and `failed` are terminal. Completion requires transition through `verifying`, a declared verification leg, `result == "pass"`, and exactly one evidence form per check: a command with integer `exit_code == 0` or an existing artefact inside the repository. Invalid transitions, verdicts, run IDs, or corrupt records raise `GateRefused` or `RunnerError` without the shown completion path persisting a new state. State paths resolved by `assert_state_path` must lie under `<​repo>/.gsd/`. Dispatch refuses a second non-terminal run for the same tool, parks ambiguous or programme-shaped selections, and uses `workbook-select` below the suite confidence threshold.

In `omp-plugin/scripts/session_steer.py`, `steer` validates plan, results, overrides, breaker, and policy inputs before producing decisions; invalid inputs raise `SteerError`. Policy values are bounded to `max_retries` 0–5, `halt_failure_ratio` in `(0, 1]`, and `min_settled` 1–100; pool sizes are bounded to 1–64. Actions include `accept`, `retry`, `escalate`, `proceed`, `hold`, `wait`, `skip`, `repin`, and `refused`, mapped to session verdicts `continue`, `done`, `await-human`, or `halt`.

In `omp-plugin/scripts/skill_chains.py`, manifest validation rejects unknown keys, duplicate entry IDs, precedence ties, unknown tools or skills, invalid workbooks, chain cycles, excessive chain depth, and `verification_participating` combined with `failure_policy: "degrade"`. `run_chain` returns findings, usage, skill, workbook, verification, or chain exit codes according to the failure encountered; degradable failures can produce a `partial` envelope.

## Connections

`omp-plugin/scripts/runner.py` imports `core_contract`, `fsio`, and `substrate_receipt`, dynamically loads `tool_registry`, `suite_route`, and `superpowers_overlay`, and conditionally loads `continuum_adapter`.

`omp-plugin/scripts/session_steer.py` dynamically loads `memory_fabric`, and in its call paths also loads `suite_route`, `fanout_dispatch`, and `workflow_stack`.

`omp-plugin/scripts/skill_chains.py` dynamically loads `superpowers_overlay` and reads `omp-plugin/registry/skill-chains.json`, `omp-plugin/registry/tools.json`, Superpowers skill files, Cursor skill files, and pstack playbook files.

## Review notes

Check that any change to `omp-plugin/scripts/runner.py` preserves the transition table, verdict evidence rules, `.gsd/` path restriction, run-ID validation, active-claim handling, selection logging, and exit-code mapping.

Check that changes to `omp-plugin/scripts/session_steer.py` preserve input validation bounds, retry and halt calculations, override handling, worker allocation, and the mapping from session verdicts to exit codes.

Check that changes to `omp-plugin/scripts/skill_chains.py` preserve strict manifest validation, precedence selection, chain expansion limits, expected-output checks, failure-policy handling, and workbook resolution rules.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
