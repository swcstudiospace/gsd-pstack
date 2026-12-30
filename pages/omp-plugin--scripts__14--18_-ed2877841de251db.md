<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/18)","sourcesHash":"ef2585ed5ea98844062fc856f43b51ec40a650c93a71aca3711614d7ab0eaba7","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (14/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements subcommand dispatch and run-state enforcement, pool and workflow-stack steering, and declarative skill-chain resolution for `/gsd-poteto` in `omp-plugin/scripts`.

## Interface

`omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `validate_verdict`, `assert_state_path`, `find_run`, `near_miss`, and exceptions `RunnerError` and `GateRefused`. Its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`; `main` is wrapped by `run_cli` under `__main__`. `dispatch` returns an exit code and a selection plus work order, preview, HITL yield, or concurrency refusal. `transition` returns the new status; `resume` and `status` return the recorded state, allowed transitions, and what is owed.

`omp-plugin/scripts/session_steer.py` exports `steer`, `normalise_policy`, `make_alternatives`, `record`, `plan_from_stack`, `explain`, and `SteerError`. Its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`. `steer` returns scope, session verdict, per-unit decisions, started units, and escalations.

`omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, `render_tool_refs`, and `ChainError`. Its CLI provides `check`, `resolve`, `run`, and `--self-test`.

## Contracts

`omp-plugin/scripts/runner.py` allows only transitions in `TRANSITIONS`: `selected -> running/blocked/failed/parked-hitl`, `running -> verifying/blocked/failed/parked-hitl`, `verifying -> done/running/blocked/failed`, and `parked-hitl -> running/blocked/failed`; `done`, `blocked`, and `failed` are terminal. Run records are written under `.gsd/<​tool>/runs/<​id>.json`; `assert_state_path` raises `GateRefused` for resolved paths outside `<​repo>/.gsd/`. Completion to `done` requires a verdict whose leg is declared by the tool, whose result is `pass`, and whose checks each carry exactly one evidence form: a command with integer `exit_code` 0, or an artefact that exists under the repo. Run IDs must fully match `[A-Za-z0-9][A-Za-z0-9._-]*`. Persisted strings are passed through `_cleaned`, except artefact paths in a validated verdict are restored by `_cleaned_verdict`. Exit codes are 0 ok, 1 fallback, 2 usage, 3 blocked/parked/refused, and 4 complete.

`omp-plugin/scripts/session_steer.py` validates plan unit IDs, duplicate IDs, statuses, pool size 1..64, result statuses and attempts, override actions, policy ranges, and breaker states, raising `SteerError` on violations. Failed units retry only within `max_retries` or by human retry override; exhausted and parked units escalate. An open breaker or human halt halts the session; a resume override is refused while the breaker is open. Session exit codes map `continue` and `done` to 0, `await-human` to 1, and `halt` to 3, with usage and I/O errors returning 2.

`omp-plugin/scripts/skill_chains.py` rejects unknown manifest or entry keys, missing required fields, duplicate IDs, unknown subcommands or skills, precedence ties at `(subcommand, invocation_point)`, chain cycles, chain depth over `max_depth`, and `verification_participating` combined with `failure_policy: degrade`. `run_chain` returns exit codes 0 through 6 for success, findings, usage, skill, workbook, verification, and chain failures.

## Connections

`omp-plugin/scripts/runner.py` imports `core_contract`, `fsio`, and `substrate_receipt`, and loads siblings `tool_registry`, `suite_route`, and `superpowers_overlay` by file path. It reads the tool registry, writes `.gsd/` run records, active claims, and `.gsd/_dispatch/selections.jsonl`, and calls `substrate_receipt.report` after terminal transitions outside the run lock.

`omp-plugin/scripts/session_steer.py` loads `memory_fabric` for scope validation, decision recording, and `explain` queries. `make_alternatives` loads `suite_route` and `fanout_dispatch`; `plan_from_stack` loads `workflow_stack`; `_run` loads the registry through `fanout_dispatch`.

`omp-plugin/scripts/skill_chains.py` lazily loads `superpowers_overlay`, reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, resolves `superpowers:` skills under `superpowers/skills/` and `cursor:` skills under `plugins/*/skills/` or `gsd-core/skills/`, and reads pstack workbooks under `plugins/pstack/` containing `/playbooks/`.

## Review notes

When `omp-plugin/scripts/runner.py` changes, check `TRANSITIONS`, verdict evidence validation, the artefact-path exception to redaction, `O_EXCL` record creation, the per-tool active-claim flock, and claim release on terminal states. Check that `dispatch` still refuses a live same-tool holder and that dry-run persists and logs nothing.

When `omp-plugin/scripts/session_steer.py` changes, check policy, breaker, and override validation boundaries, fresh-worker selection when the pool has one slot, sequential wave gating in `_blocker`, and the halt, continue, await-human, and done verdict derivation.

When `omp-plugin/scripts/skill_chains.py` changes, check strict key rejection, precedence selection and skipped-entry recording, chain expansion order and deduplication, `expected_output` non-emptiness, and the mapping from failure policy and verification participation to exit codes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
