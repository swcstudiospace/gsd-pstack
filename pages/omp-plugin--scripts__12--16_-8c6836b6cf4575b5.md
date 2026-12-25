<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/16)","sourcesHash":"fc85193798471db658c1856f232f00a934c39c5599b9776cb9ef5a663a18c7a1","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (12/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides the dispatch and enforcement core, session steering, and declarative skill-chain execution for `/gsd-poteto` subcommands.

## Interface

- `omp-plugin/scripts/runner.py`: CLI `dispatch`, `transition`, `resume`, `status`, and `--self-test` via `main()`; programmatic `dispatch()`, `transition()`, `resume()`, `select_tool()`, `score_tool()`, `near_miss()`, `validate_verdict()`, `assert_state_path()`, `find_run()`, plus `RunnerError` and `GateRefused`. Exit codes are `0` ok, `1` fallback, `2` usage, `3` blocked/parked/refused, `4` complete.
- `omp-plugin/scripts/session_steer.py`: CLI `steer`, `from-stack`, `explain`, and `--self-test`; programmatic `steer()`, `plan_from_stack()`, `make_alternatives()`, `record()`, `explain()`, and `normalise_policy()`, raising `SteerError`. Exit codes map session verdicts `continue`/`done` to `0`, `await-human` to `1`, `halt` to `3`, and usage/IO errors to `2`.
- `omp-plugin/scripts/skill_chains.py`: CLI `check`, `resolve`, `run`, and `--self-test`; programmatic `load()`, `validate()`, `check()`, `resolve()`, `run_chain()`, `chosen_entries()`, and `render_tool_refs()`, raising `ChainError`. Exit codes are `0`–`6` for ok, findings, usage, skill, workbook, verification, and chain errors.

## Contracts

- `omp-plugin/scripts/runner.py`: state paths must resolve under `<​repo>/.gsd/` or `assert_state_path()` raises `GateRefused`. Records are created with `O_EXCL`, later writes are atomic via `fsio.atomic_write`, and a per-tool `active.json` claim is held under `flock`. `TRANSITIONS` allows only `selected -> running/blocked/failed/parked-hitl`, `running -> verifying/blocked/failed/parked-hitl`, `verifying -> done/running/blocked/failed`, and `parked-hitl -> running/blocked/failed`; `done`, `blocked`, and `failed` are terminal. `done` requires a verdict whose `leg` is declared by the tool, `result == "pass"`, and non-empty `checks` each with exactly one evidence form: a command with integer `exit_code == 0`, or an artefact path that exists under the repo. Persisted strings are passed through `core_contract.scrub` with `[REDACTED]`, except verdict artefact paths, which are retained after UTF-8 replacement. Explicit `--tool` wins over scoring, a recognised first token wins next; autonomous selection falls back to `workbook-select` below `suite_route.CONFIDENCE_THRESHOLD`, and materially different rivals within `AMBIGUITY_MARGIN = 1` or programme-shaped prompts park with exit `3`. `dry_run` persists, claims, and logs nothing.
- `omp-plugin/scripts/session_steer.py`: `steer()` validates plan unit ids, statuses, waves, workers, workbooks, results, overrides, breaker state, and policy bounds before deciding. `ok` accepts, failed units retry on a fresh worker while attempts allow, exhausted or parked units escalate, and sequential plans gate later waves on earlier success. An open breaker, a human `halt`, or the failure-ratio threshold halts new work; a `resume` override does not clear an open breaker and is returned as `refused`. Human `pin` to a non-registry tool is refused when a registry is supplied.
- `omp-plugin/scripts/skill_chains.py`: `validate()` returns findings for unknown keys, missing fields, duplicate ids, non-registry subcommands, precedence ties, unresolvable or non-worker skills, missing or non-pstack workbooks, invalid `expected_output` fields, `verification_participating` with `failure_policy: "degrade"`, chain cycles, and chain depth over `max_depth`. `resolve()` picks the highest-precedence entry per invocation point and records others as skipped. `run_chain()` re-checks cycles and depth, enforces `requires` for `goal`/`phase`, asserts every `expected_output` field is non-empty, and maps failures by policy to degraded `partial` output or the corresponding exit code.

## Connections

- `omp-plugin/scripts/runner.py` imports `core_contract` and `fsio` directly and loads sibling modules `tool_registry`, `suite_route`, and `superpowers_overlay` by file path. It reads the registry, writes run records under `.gsd/<​tool>/runs/`, an active claim per tool, and selection log lines through `suite_route.append_selection_log`.
- `omp-plugin/scripts/session_steer.py` loads sibling `memory_fabric` for scope validation, text cleaning, `publish`, and `query`; lazily loads `suite_route`, `fanout_dispatch`, and `workflow_stack` for alternatives, registry loading, and stack plans. `record()` mirrors non-`wait` decisions into the fabric with clipped free text.
- `omp-plugin/scripts/skill_chains.py` lazily loads `superpowers_overlay`, reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, resolves `superpowers:<​id>` skills from overlay data plus `superpowers/skills/<​id>/SKILL.md`, resolves `cursor:<​name|path>` under `plugins/*/skills/` and `gsd-core/skills/`, and reads pstack playbooks under `plugins/pstack/**/playbooks/*.md`.

## Review notes

- Check that any new state write in `omp-plugin/scripts/runner.py` still passes through `assert_state_path()` and that `dispatch()` keeps record creation before work-order return, claim acquisition after record creation, and claim release only on terminal transitions.
- Check that changes to `validate_verdict()` preserve the exactly-one-evidence rule and the integer type check on `exit_code`, and that `_cleaned_verdict()` remains the only place artefact paths bypass redaction.
- Check that `score_tool()` suppresses bare-name cue matches so a tool name contributes a single `+5`, and that `select_tool()` still returns `warnings`/`near_miss` without changing the underlying selection unless `strict_first_token` is set.
- Check that `steer()` in `omp-plugin/scripts/session_steer.py` remains deterministic, that overrides cannot reopen an open breaker, and that fresh-worker allocation never reuses the failed worker except for the single-slot case.
- Check that `validate()` and `run_chain()` in `omp-plugin/scripts/skill_chains.py` stay consistent on cycle/depth detection, precedence ties, and the `degrade` prohibition for verification-participating entries.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
