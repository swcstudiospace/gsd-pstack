<!-- openwiki:v1 {"module":"omp-plugin/scripts (13/17)","sourcesHash":"ef2585ed5ea98844062fc856f43b51ec40a650c93a71aca3711614d7ab0eaba7","sourceSha":"f6323a407d27ed3a8ebcf5eb70dadf0b47bd03bc","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (13/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides the enforcement, steering, and skill-chain tooling for `/gsd-poteto` subcommands in `omp-plugin/scripts/runner.py`, `omp-plugin/scripts/session_steer.py`, and `omp-plugin/scripts/skill_chains.py`.

## Interface

- `omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, `clean_text`, and `self_test`; its CLI `main` exposes `dispatch`, `transition`, `resume`, `status`, and `--self-test`, and is wrapped by `run_cli` so unexpected exceptions return exit 2.
- `omp-plugin/scripts/session_steer.py` exports `steer`, `normalise_policy`, `make_alternatives`, `record`, `plan_from_stack`, `explain`, and `self_test`; its CLI exposes `steer`, `from-stack`, `explain`, and `--self-test`.
- `omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, and `render_tool_refs`; its CLI exposes `check`, `resolve`, `run`, and `--self-test`.

## Contracts

- In `omp-plugin/scripts/runner.py`, run states follow `TRANSITIONS`: `selected -> running -> verifying -> done`, with `blocked`, `failed`, and `parked-hitl` reachable as listed; `done`, `blocked`, and `failed` are terminal. `transition` holds the run's `.lock` flock from re-read to claim release, rejects unknown or disallowed transitions, and supports `expect_transitions` to refuse stale callers.
- Completion in `omp-plugin/scripts/runner.py` requires `validate_verdict` to pass: the verdict leg must be declared by the tool, `result` must be `"pass"`, checks must be non-empty and named, and each check's evidence must be exactly one of a command with integer `exit_code` 0 or an artefact path that exists inside the repo. Failed validation raises `GateRefused` and leaves the record unchanged.
- `omp-plugin/scripts/runner.py` enforces single-writer state via `assert_state_path`, which resolves paths and refuses anything outside `<​repo>/.gsd/`; run records are created with `O_EXCL` and later persisted atomically. `dispatch` records the run before returning a work order, parks ambiguous or programme-shaped selections (exit 3), falls back to `workbook-select` below the router threshold (exit 1), and with `dry_run=True` persists and logs nothing.
- Persisted text in `omp-plugin/scripts/runner.py` passes through `clean_text`/`_cleaned`, which redacts secret-shaped tokens via `core_contract.scrub`; `_cleaned_verdict` restores artefact paths unredacted so they still resolve. Run ids must match `RUN_ID_RE`.
- In `omp-plugin/scripts/session_steer.py`, `steer` validates plan, results, overrides, breaker, and policy, raising `SteerError` on malformed input; policy bounds are `max_retries` 0..5, `halt_failure_ratio` in (0, 1], and `min_settled` 1..100. Failed units retry on a fresh worker within budget and escalate beyond it; parked units always escalate; an open breaker or failure-ratio halt stops new starts, and a `resume` override cannot override an open breaker.
- In `omp-plugin/scripts/skill_chains.py`, `validate` rejects unknown keys, duplicate ids, precedence ties at `(subcommand, invocation_point)`, dangling or non-worker skill references, missing or non-pstack workbooks, chain cycles, and depth over `max_depth`; `verification_participating: true` with `failure_policy: "degrade"` is rejected. `run_chain` re-checks cycles and depth at runtime and maps failures to exit codes 1-6.

## Connections

- `omp-plugin/scripts/runner.py` loads siblings `tool_registry`, `suite_route`, and `superpowers_overlay` via `_load_sibling`, and imports `core_contract`, `fsio`, and `substrate_receipt`; selection scoring delegates to `suite_route` patterns and `tool_registry` data, and terminal transitions call `substrate_receipt.report`.
- `omp-plugin/scripts/session_steer.py` loads `memory_fabric` for scoped decision records, and loads `suite_route`, `fanout_dispatch`, and `workflow_stack` for alternatives and stack-derived plans.
- `omp-plugin/scripts/skill_chains.py` lazily loads `superpowers_overlay`, reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, and resolves `superpowers:` and `cursor:` skill references to `SKILL.md` files and pstack playbook paths under the repo.

## Review notes

- When changing `omp-plugin/scripts/runner.py`, check transition-table edits against terminal-state handling, the active-claim flock protocol, verdict evidence rules, and the artefact-path redaction exception; scoring changes need review of the bare-name +5 suppression logic and the ambiguity/programme parking thresholds.
- When changing `omp-plugin/scripts/session_steer.py`, check validation bounds, sequential-versus-pool gating in `_blocker`, fresh-worker allocation, and halt/verdict precedence, since small changes alter which units start.
- When changing `omp-plugin/scripts/skill_chains.py`, check schema strictness, precedence selection in `chosen_entries`, cycle/depth checks in both `validate` and `_expand`, and the failure-policy-to-exit-code mapping in `_failure`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
