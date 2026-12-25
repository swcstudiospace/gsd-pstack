<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/16)","sourcesHash":"96583e6d3e3a20ddd82ded8d9f923617532eb1aa97b3d49b4a4873f9f97fa57d","sourceSha":"942753960d0f360b5c1b2dd47bbca73b1366acef","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (12/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides three standard-library Python tools for dispatching recorded subcommand runs, steering pooled or sequential work sessions, and validating and invoking declarative skill chains.

## Interface

- `omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, and `atomic_write_json`. Its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`, returning exit codes 0–4 for success, fallback, usage error, refusal/blocking/parking, and completion.
- `omp-plugin/scripts/session_steer.py` exports `steer`, `normalise_policy`, `make_alternatives`, `record`, `plan_from_stack`, and `explain`. Its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`; session verdicts map to exits 0, 1, 3, with 2 for usage or I/O errors.
- `omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, and `render_tool_refs`. Its CLI provides `check`, `resolve`, `run`, and `--self-test`, with distinct exits for findings, usage, skill, workbook, verification, and chain failures.

## Contracts

- In `omp-plugin/scripts/runner.py`, runs follow `selected -> running -> verifying -> done`, with `blocked`, `failed`, and `parked-hitl` reachable only as listed in `TRANSITIONS`. State writes must resolve under `<​repo>/.gsd/`; writes use a same-directory temporary file, `fsync`, and `os.replace`, while initial records use `O_EXCL`. Completion to `done` requires a declared verification leg, `result == "pass"`, and at least one named check carrying exactly one evidence form: a command with integer `exit_code == 0` or an artefact existing under the repo. Any guard failure raises `GateRefused` or `RunnerError` before persisting that transition.
- `omp-plugin/scripts/runner.py` selection gives explicit names and exact first-token names priority, parks materially different near-ties and programme-shaped prompts, and falls back to `workbook-select` below `suite_route.CONFIDENCE_THRESHOLD`. Non-dry-run dispatch refuses when another non-terminal run owns the same tool, using a scan plus an `fcntl.flock`-serialised `active.json` claim.
- In `omp-plugin/scripts/session_steer.py`, invalid plans, results, policies, breakers, or overrides raise `SteerError`. Failed units retry only within `max_retries` on a fresh worker, then escalate; parked units escalate; sequential units wait for earlier waves, while pool units wait for same-tool predecessors and free slots. An open breaker, human halt, or unresumed failure-ratio halt blocks new starts.
- In `omp-plugin/scripts/skill_chains.py`, validation rejects unknown keys, missing fields, duplicate ids, precedence ties, dangling or non-worker skills, escaping or ambiguous Cursor paths, non-playbook workbooks, and `verification_participating` combined with `degrade`. Chain cycles and depth are checked statically and again during expansion; missing `expected_output` fields fail the entry unless its policy is `degrade`.

## Connections

- `omp-plugin/scripts/runner.py` dynamically loads sibling `tool_registry`, `suite_route`, and `superpowers_overlay` modules, delegates selection logging to `suite_route.append_selection_log`, and stores runs and claims under `.gsd/`.
- `omp-plugin/scripts/session_steer.py` loads `memory_fabric` for scope validation, querying, and publishing; it lazily loads `suite_route`, `fanout_dispatch`, and `workflow_stack` for alternatives, registry access, and stack plans.
- `omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, lazily loads `superpowers_overlay`, and resolves skill files and pstack workbooks inside the repository.

## Review notes

- When changing `omp-plugin/scripts/runner.py`, check `TRANSITIONS`, exit-code mapping, claim/release ordering, record-before-work-order persistence, and the single +5 bare-name scoring suppression together.
- When changing `omp-plugin/scripts/session_steer.py`, check validation ranges, override precedence, slot accounting, fresh-worker selection in single-slot pools, and scrub-before-truncate behaviour in `_clip`.
- When changing `omp-plugin/scripts/skill_chains.py`, check precedence selection and skipped-entry reporting, runtime versus static cycle/depth checks, `degrade` handling, and workbook emptiness handling.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
