<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/16)","sourcesHash":"1e862ee4bef1ef00d5c9c186dacc32f01bd9efee30c4a51171bf5691ac28e853","sourceSha":"59c8d5f23a11da0f68f3fb33a3ecda1fbaa85fdc","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (12/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides the dispatch, state-gating, session-steering, and skill-chain machinery for `/gsd-poteto` subcommands.

## Interface

`omp-plugin/scripts/runner.py` exposes `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `find_run`, and `self_test`; its CLI provides `dispatch`, `transition`, `resume`, `status`, and `--self-test`, returning exit codes `0`–`4` for success, fallback, usage error, blocked/parked/refusal, and completion.

`omp-plugin/scripts/session_steer.py` exposes `steer`, `normalise_policy`, `plan_from_stack`, `make_alternatives`, `record`, `explain`, and `self_test`; its CLI provides `steer`, `from-stack`, `explain`, and `--self-test`, mapping session verdicts `continue`/`done` to `0`, `await-human` to `1`, `halt` to `3`, and errors to `2`.

`omp-plugin/scripts/skill_chains.py` exposes `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, and `render_tool_refs`; its CLI provides `check`, `resolve`, `run`, and `--self-test`, with exit codes `0`–`6` distinguishing findings, usage, skill, workbook, verification, and chain failures.

## Contracts

In `omp-plugin/scripts/runner.py`, `TRANSITIONS` permits only `selected -> running/blocked/failed/parked-hitl`, `running -> verifying/blocked/failed/parked-hitl`, `verifying -> done/running/blocked/failed`, and `parked-hitl -> running/blocked/failed`; `done`, `blocked`, and `failed` are terminal. `transition` to `done` calls `validate_verdict`, which requires a dict verdict whose `leg` is in the tool's declared playbooks, artefacts, or `ww_task`, whose `result` is `"pass"`, and whose non-empty `checks` each carry exactly one of command evidence with integer `exit_code == 0` or an artefact that exists under the repo; violations raise `GateRefused` before persisting. `assert_state_path` raises `GateRefused` for resolved paths outside `<​repo>/.gsd/`. Selection gives explicit `--tool` and exact first-token names precedence, parks programme-shaped prompts only when a scope marker matches and total distinct markers reach `PROGRAMME_MARKER_THRESHOLD = 3`, parks when materially different tools (differing `kind` or `subagent`) score within `AMBIGUITY_MARGIN = 1` at or above `suite_route.CONFIDENCE_THRESHOLD`, otherwise falls back to `workbook-select` below that threshold; `score_tool` suppresses name-literal matches so a bare name contributes a single `+5`. `near_miss` only warns unless `strict_first_token` raises `RunnerError`. Real `dispatch` pre-scans for non-terminal same-tool records, creates the record with `O_EXCL`, then claims `<​tool>/active.json` under `flock`; the loser deletes its own record and returns a refusal naming the holder, while terminal transitions release the claim. `dry_run` persists and logs nothing.

In `omp-plugin/scripts/session_steer.py`, `steer` validates policy ranges (`max_retries 0..5`, `halt_failure_ratio (0,1]`, `min_settled 1..100`), plan unit ids against `UNIT_RE` with unique ids and `pool_size 1..64`, result statuses and attempts, and override actions; unknown-unit overrides and pins to non-registry tools become `refused` decisions. `ok` maps to `accept`, `failed` with `attempts <​= max_retries` to `retry` with `fresh_worker=True` and a worker different from the previous when possible, exhausted failures and parked units to `escalate`, and pending units to `proceed`/`hold` subject to sequential wave gating or same-tool predecessor gating and free slots (`pool_size` minus running). An open breaker, human `halt`, or exhausted/settled ratio at or above `halt_failure_ratio` once `min_settled` is reached halts the session; `resume` clears only the ratio halt and is `refused` when the breaker is open.

In `omp-plugin/scripts/skill_chains.py`, `validate` rejects unknown top-level or entry keys, missing required fields, duplicate ids, non-kebab ids over 64 chars, purpose over 200 chars, precedence outside `1..100` or tied at `(subcommand, invocation_point)`, skills lists outside `1..8` or with duplicates, `expected_output` fields outside `RESULT_FIELDS`, workbooks not matching `plugins/pstack/.../playbooks/*.md` or not resolving inside the repo, and `verification_participating` combined with `failure_policy: "degrade"`. Skill references must be `superpowers:<​id>` for worker-audience overlay skills with an existing `SKILL.md`, or `cursor:<​name|path>` resolving to exactly one in-repo file. `chain` references are checked statically and again in `run_chain` via `_expand` for unknown entries, cycles, and depth over `max_depth`. `chosen_entries` picks the highest-precedence entry per invocation point and records others as skipped; `run_chain` returns `EXIT_USAGE` when a `requires` input (`goal`/`phase`) is missing, degrades only non-verification failures under `degrade` (envelope status `partial`), and otherwise maps failures through `_failure` to verification, workbook, or skill exit codes.

## Connections

`omp-plugin/scripts/runner.py` inserts its own directory into `sys.path`, imports `fsio`, and loads siblings `tool_registry`, `suite_route`, and `superpowers_overlay` via `_load_sibling`; it reads the registry through `tool_registry.load_registry`, scores suite-linked tools through `suite_route.entry_hits` and `suite_route.cue_head`, logs selections through `suite_route.append_selection_log`, and writes run records under `.gsd/<​tool>/runs/` and `.gsd/_dispatch/selections.jsonl`.

`omp-plugin/scripts/session_steer.py` loads `memory_fabric` at import, and lazily loads `suite_route`, `fanout_dispatch`, and `workflow_stack` inside `make_alternatives` and `plan_from_stack`; `record` publishes decisions through `fabric.publish` and `explain` reads them through `fabric.query`.

`omp-plugin/scripts/skill_chains.py` lazily loads `superpowers_overlay` through `_overlay_module`, reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json` relative to the repo, and resolves workbook and skill files from the repo tree.

## Review notes

Check any change to `TRANSITIONS`, exit-code mapping, or `validate_verdict` evidence typing (notably the `type(...) is int` guard against boolean exit codes), and confirm refused transitions leave the record unchanged. Check claim ordering in `dispatch` (`O_EXCL` creation before `_claim_active`, record retained after a successful claim) and that `_release_active` only releases its own run's claim. Check `score_tool` suppression logic and `suite_route.CONFIDENCE_THRESHOLD` interplay so the bare-name `+5` is never double-counted. In `omp-plugin/scripts/session_steer.py`, check slot accounting (`slots` decremented for both `proceed` and `retry`), `_fresh_worker` single-slot reuse, and that `resume` never clears a breaker or human halt. In `omp-plugin/scripts/skill_chains.py`, check `_expand` depth accounting against `max_depth`, frontmatter parsing in `_frontmatter`, and `_clip` scrub-before-truncate ordering in `omp-plugin/scripts/session_steer.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
