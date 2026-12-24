<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/16)","sourcesHash":"9da3e70815fc794f42baeaf84cb5bcd4ec5fb50e97f78c2cffd0e7bdaf50ce4f","sourceSha":"8932b56c47c36fa0f63fed041ec7418d544af812","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (12/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase enforces `/gsd-poteto` subcommand dispatch, session steering decisions, and declarative skill-chain invocation through standalone Python CLIs.

## Interface

In `omp-plugin/scripts/runner.py`: `dispatch`, `transition`, `resume`, `select_tool`, `score_tool`, `near_miss`, `validate_verdict`, `assert_state_path`, `atomic_write_json`, `find_run`, `run_record_path`, and CLI subcommands `dispatch|transition|resume|status` plus `--self-test`; exits `0` ok, `1` fallback, `2` usage, `3` blocked/parked/refused, `4` complete.

In `omp-plugin/scripts/session_steer.py`: `steer`, `normalise_policy`, `make_alternatives`, `plan_from_stack`, `record`, `explain`, and CLI subcommands `steer|from-stack|explain` plus `--self-test`; session verdict maps via `EXIT` to `0` continue/done, `1` await-human, `3` halt, `2` usage/io.

In `omp-plugin/scripts/skill_chains.py`: `load`, `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, `render_tool_refs`, and CLI subcommands `check|resolve|run` plus `--self-test`; exits `0`–`6` distinguish findings, usage, skill, workbook, verification, and chain failures.

## Contracts

`omp-plugin/scripts/runner.py` allows only transitions in `TRANSITIONS`, with `done|blocked|failed` terminal. `done` is reachable only from `verifying`; `validate_verdict` requires a declared leg, `result == "pass"`, at least one named check, and exactly one evidence form: command with integer `exit_code == 0` or an artefact existing under the repo. `assert_state_path` refuses resolved paths outside `<​repo>/.gsd/`. Creation uses `O_EXCL`; later writes use temp-file, `fsync`, `os.replace`. Explicit `--tool` or a normalised first token wins; otherwise scoring uses suite patterns and registry cues, falls back to `workbook-select` below `suite_route.CONFIDENCE_THRESHOLD`, and parks for HITL when materially different rivals score within `AMBIGUITY_MARGIN` or when programme markers reach the threshold. A live same-tool claim blocks concurrent dispatch; `dry_run` persists and logs nothing. Near-miss first tokens only add warnings unless `strict_first_token` raises `RunnerError` before recording.

`omp-plugin/scripts/session_steer.py` validates policy ranges, plan unit ids/status/fields, result statuses and attempts, breaker state, and override actions, raising `SteerError` on violation. `ok` accepts; failed units retry on a fresh worker within `max_retries`, then escalate; parked units escalate. Pool mode blocks same-tool successors and enforces free slots; sequential mode blocks on any earlier-wave unit not `ok|accepted|skipped`. An open breaker, human halt, or failure-ratio halt holds new work; `resume` cannot clear an open breaker, and `pin` to a non-registry tool or overrides naming unknown units produce `refused` decisions.

`omp-plugin/scripts/skill_chains.py` rejects unknown keys, missing required entry fields, duplicate ids, precedence ties at `(subcommand, invocation_point)`, unknown subcommands or invocation points, out-of-range precedence, and `verification_participating` with `failure_policy: degrade`. Skill references must resolve: superpowers skills must exist and have `audience == worker`; cursor names must be unambiguous and paths must stay inside the repo. Workbooks must be existing `plugins/pstack/**/playbooks/*.md` paths. `chain` cycles and depth over `max_depth` are findings at validation and re-checked at runtime. At runtime, missing `requires` inputs return usage, empty `expected_output` fields fail the entry, and degrade applies only to non-verification entries.

## Connections

`omp-plugin/scripts/runner.py` loads siblings `tool_registry`, `suite_route`, and `superpowers_overlay` via `importlib.util`, reads the registry, and writes run records, `active.json` claims, and `.gsd/_dispatch/selections.jsonl` via `suite_route.append_selection_log`.

`omp-plugin/scripts/session_steer.py` loads `memory_fabric` at import, and lazily `suite_route`, `fanout_dispatch`, and `workflow_stack` for alternatives and stack plans; `record` publishes decisions through `memory_fabric.publish` and `explain` reads them via `memory_fabric.query`.

`omp-plugin/scripts/skill_chains.py` lazily loads `superpowers_overlay`, and reads `omp-plugin/registry/skill-chains.json`, `omp-plugin/registry/tools.json`, superpowers skill files under `superpowers/skills/`, cursor skills under `plugins/*/skills/` and `gsd-core/skills/`, and pstack workbooks.

## Review notes

Check any change to `TRANSITIONS`, `validate_verdict`, `assert_state_path`, claim/flock ordering, or selection thresholds against refusal cases leaving records unchanged. Check steering changes for deterministic ordering, slot accounting, blocker semantics in both modes, and halt precedence. Check skill-chain changes for strict-schema drift, runtime versus validation parity on cycles/depth, and exit-code mapping for degraded, skill, workbook, and verification failures.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
