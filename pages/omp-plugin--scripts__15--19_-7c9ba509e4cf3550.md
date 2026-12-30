<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/19)","sourcesHash":"2cdf636977b09e31ebcaaa9037bbb288b11b1e44e03f7793fa8ea867b3b1dc99","sourceSha":"684ed2eacd244924684db936f6ec454eb66cced3","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (15/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase enforces, steers, and cross-references `/gsd-poteto` subcommand runs through recorded state, pure session decisions, and declarative skill chains.

## Interface

- `omp-plugin/scripts/runner.py` exports `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, and `clean_text`; its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`. Callers receive an exit code plus a selection, work order, refusal, HITL yield, or resume report.
- `omp-plugin/scripts/session_steer.py` exports `steer`, `plan_from_stack`, `make_alternatives`, `record`, `explain`, and `normalise_policy`; its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`.
- `omp-plugin/scripts/skill_chains.py` exports `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, and `render_tool_refs`; its CLI provides `check`, `resolve`, `run`, and `--self-test`.

## Contracts

- In `omp-plugin/scripts/runner.py`, run records live only under `.gsd/<​tool>/runs/`; `assert_state_path` raises `GateRefused` for resolved paths outside `<​repo>/.gsd/`. States follow `selected -> running -> verifying -> done`, with `blocked`, `failed`, and `parked-hitl` as coded; `done`, `blocked`, and `failed` are terminal. `done` requires transition through `verifying`, a declared verification leg, `result == "pass"`, and each check to have exactly one evidence form: command with integer `exit_code == 0`, or an existing artefact inside the repo. Invalid transitions, moved-on `expect_transitions`, or failed verdicts raise `GateRefused` and leave the persisted record unchanged.
- `omp-plugin/scripts/runner.py` validates run IDs against `[A-Za-z0-9][A-Za-z0-9._-]*`, creates records with `O_EXCL`, writes later transitions atomically with mode `0o600`, holds `<​run_id>.lock` from re-read to claim release, and scrubs persisted strings through `core_contract.scrub`, except verdict artefact paths are restored after cleaning. Explicit names and exact first tokens win; autonomous scoring uses the suite threshold, falls back to `workbook-select` below it, and parks materially different rivals within `AMBIGUITY_MARGIN = 1`. Programme-shaped prompts park only with a scope marker and at least three total markers. Live same-tool runs refuse dispatch with `EXIT_BLOCKED`; `dry_run` persists and logs nothing.
- In `omp-plugin/scripts/session_steer.py`, `steer` validates plan, results, overrides, breaker, and policy before deciding. `ok` accepts; failed units retry on a fresh worker within `max_retries`, then escalate; parked units escalate. Pool mode gates same-tool predecessors and free slots; sequential mode gates earlier waves. An open breaker, human halt, or exhausted share at or above `halt_failure_ratio` after `min_settled` halts; `resume` does not clear an open breaker and is recorded as `refused`.
- In `omp-plugin/scripts/skill_chains.py`, `validate` rejects unknown keys, missing fields, duplicate IDs, precedence ties, dangling or non-worker skills, escaping or ambiguous Cursor paths, non-pstack or missing workbooks, chain cycles, depth over `max_depth`, and `verification_participating` with `failure_policy: "degrade"`. `run_chain` re-checks cycles and depth, requires declared `goal`/`phase` inputs, checks every `expected_output` field is non-empty, and maps failures to exit codes `0`–`6`; degradable failures produce `status: "partial"`.

## Connections

- `omp-plugin/scripts/runner.py` imports `core_contract`, `fsio`, and `substrate_receipt`, and dynamically loads `tool_registry`, `suite_route`, and `superpowers_overlay`; when the continuum package is installed and mirroring is enabled, it also loads `continuum_adapter` after persistence.
- `omp-plugin/scripts/session_steer.py` loads `memory_fabric` for scoped decision records, and loads `suite_route`, `fanout_dispatch`, and `workflow_stack` for alternatives and stack-derived plans.
- `omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, loads `superpowers_overlay`, and resolves Superpowers files, Cursor-plugin or GSD-Core `SKILL.md` files, and `plugins/pstack/.../playbooks/*.md` workbooks.

## Review notes

- For `omp-plugin/scripts/runner.py`, check lock scope, claim release on terminal states, record creation before work-order return, redaction exceptions, bare-name `+5` suppression, dry-run side effects, and that substrate and continuum calls stay outside the record lock.
- For `omp-plugin/scripts/session_steer.py`, check slot accounting, fresh-worker selection when `pool_size == 1`, override precedence against hard constraints, deterministic ordering, and scrub-before-truncate behaviour in `_clip`.
- For `omp-plugin/scripts/skill_chains.py`, check that validation and runtime expansion agree on cycles and depth, precedence selection records skipped entries, and verification-participating entries never degrade.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
