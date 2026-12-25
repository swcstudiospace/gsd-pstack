<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/16)","sourcesHash":"98881ac047988d414bf4fab7d1bc457dbff982ac30ead2861f075a1f749ddc3f","sourceSha":"28a30cfb6b6d3350f7fab11c39d1cebfd9da493e","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (12/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase enforces `/gsd-poteto` subcommand dispatch, run-state transitions, session steering decisions, and declarative skill-chain resolution and invocation.

## Interface

- `omp-plugin/scripts/runner.py`: CLI `dispatch`, `transition`, `resume`, `status`, `--self-test`. Exported entry points include `dispatch()`, `transition()`, `resume()`, `select_tool()`, `score_tool()`, `near_miss()`, `validate_verdict()`, `assert_state_path()`, `find_run()`, plus exceptions `RunnerError` and `GateRefused`.
- `omp-plugin/scripts/session_steer.py`: CLI `steer`, `from-stack`, `explain`, `--self-test`. Exported entry points include `steer()`, `plan_from_stack()`, `make_alternatives()`, `record()`, `explain()`, `normalise_policy()`, plus `SteerError`.
- `omp-plugin/scripts/skill_chains.py`: CLI `check`, `resolve`, `run`, `--self-test`. Exported entry points include `load()`, `check()`, `validate()`, `resolve()`, `run_chain()`, `chosen_entries()`, `render_tool_refs()`, plus `ChainError`.

## Contracts

- `omp-plugin/scripts/runner.py`: State machine is `selected -> running -> verifying -> done`, with `blocked`, `failed`, `parked-hitl` reachable only as listed in `TRANSITIONS`; `done`, `blocked`, `failed` are terminal. `done` requires transition from `verifying`, a declared verification leg, `result == "pass"`, at least one check, and exactly one evidence form per check: command with integer `exit_code == 0`, or an artefact that exists under the repo. State paths must resolve inside `.gsd/` or `GateRefused` is raised. Selection prefers explicit `--tool`, then an exact first-token name, then programme-shaped parking, then scored autonomous selection; below `suite_route.CONFIDENCE_THRESHOLD` it falls back to `workbook-select`, and materially different rivals within `AMBIGUITY_MARGIN = 1` park for HITL. A live non-terminal same-tool run refuses dispatch. Prompts, notes, and verdicts are passed through `core_contract.scrub`; verdict artefact paths are restored after cleaning.
- `omp-plugin/scripts/session_steer.py`: `steer()` validates policy ranges, plan shape, results, breaker state, and overrides before deciding. `ok` accepts; failed units retry on a fresh worker within `max_retries`, then escalate; parked units escalate. Pool mode blocks same-tool successors and enforces free worker slots; sequential mode blocks later waves until earlier waves are `ok`, `accepted`, or `skipped`. An open breaker, human halt, or failure-ratio halt stops new starts; `resume` clears only the ratio halt and is refused when the breaker is open.
- `omp-plugin/scripts/skill_chains.py`: Manifest validation rejects unknown keys, missing fields, duplicate ids, invalid subcommands, invalid invocation points, precedence ties, duplicate skill refs, unresolved skills/workbooks, and `verification_participating` with `failure_policy == "degrade"`. Chain cycles and depth over `max_depth` are findings at validation and re-checked at runtime. `run_chain()` returns exit `2` when required `goal`/`phase` inputs are missing, degrades only non-verification failures under `degrade`, and otherwise maps failures to skill, workbook, verification, chain, findings, or usage exit codes.

## Connections

- `omp-plugin/scripts/runner.py` imports `core_contract` and `fsio`, dynamically loads sibling `tool_registry`, `suite_route`, and `superpowers_overlay`, reads the registry, writes run records under `.gsd/<​tool>/runs/`, writes `active.json` claims, and appends selection logs through `suite_route.append_selection_log`.
- `omp-plugin/scripts/session_steer.py` dynamically loads `memory_fabric`; `make_alternatives()` also loads `suite_route` and `fanout_dispatch`; `plan_from_stack()` loads `workflow_stack`; `record()` publishes decisions through `memory_fabric.publish`.
- `omp-plugin/scripts/skill_chains.py` reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, lazily loads `superpowers_overlay`, resolves Superpowers and Cursor `SKILL.md` files, and reads declared pstack workbook files to compute digests, headings, and `workbook_call` parameters.

## Review notes

- In `omp-plugin/scripts/runner.py`, check transition-table changes against `resume()` owed messages, exit-code mapping, claim release on terminal states, `O_EXCL` record creation, flock claim ordering, dry-run non-persistence, bare-name `+5` suppression in `score_tool()`, near-miss normalization, and the artefact-path redaction exception in `_cleaned_verdict()`.
- In `omp-plugin/scripts/session_steer.py`, check slot accounting, fresh-worker choice when only one slot exists, same-tool versus wave gating, override precedence, unknown-unit and unknown-tool refusals, halt-code composition, and `_compact()` clipping after scrubbing.
- In `omp-plugin/scripts/skill_chains.py`, check that validation and runtime `_expand()` stay aligned on cycles/depth, precedence choice stays deterministic, Cursor path containment and ambiguity checks cover new roots, frontmatter parsing assumptions hold, and workbook handling remains read/digest/parameter construction rather than separate execution.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
