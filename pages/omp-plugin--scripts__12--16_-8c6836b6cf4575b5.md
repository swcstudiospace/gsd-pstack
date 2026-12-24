<!-- openwiki:v1 {"module":"omp-plugin/scripts (12/16)","sourcesHash":"71b2055bcc0f431dab5cacd5b54acb24995cb1fcfd8ba7b369985d489ac2c9c2","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/runner.py","omp-plugin/scripts/session_steer.py","omp-plugin/scripts/skill_chains.py"]} -->
# omp-plugin/scripts (12/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides stdlib-only CLI tools that dispatch subcommand runs, steer pool/stack sessions, and resolve declarative skill chains under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/runner.py`: CLI `dispatch`, `transition`, `resume`, `status`, `--self-test`; exit codes `0` ok, `1` fallback, `2` usage, `3` blocked/parked/refused, `4` complete. Exported helpers include `select_tool`, `score_tool`, `near_miss`, `dispatch`, `transition`, `resume`, `validate_verdict`, `assert_state_path`, `find_run`, `atomic_write_json`; `main()` and `self_test()` are the in-file callers shown.
- `omp-plugin/scripts/session_steer.py`: CLI `steer`, `from-stack`, `explain`, `--self-test`; core function `steer()`, plus `plan_from_stack`, `make_alternatives`, `record`, `explain`, `normalise_policy`. Verdict-to-exit mapping is `continue`/`done: 0`, `await-human: 1`, `halt: 3`, validation/IO errors `2`.
- `omp-plugin/scripts/skill_chains.py`: CLI `check`, `resolve`, `run`, `--self-test`; functions `validate`, `check`, `chosen_entries`, `resolve`, `run_chain`, `render_tool_refs`. Exit codes `0` ok, `1` findings, `2` usage, `3` skill, `4` workbook, `5` verification, `6` chain.

## Contracts

- `runner.py` enforces state machine `selected -> running -> verifying -> done`, with `blocked`, `failed`, `parked-hitl` as specified in `TRANSITIONS`; terminal states are `done`, `blocked`, `failed`. `done` requires a verdict whose `leg` is declared by the tool, `result == "pass"`, at least one named check, and exactly one evidence form: `command` with integer `exit_code == 0`, or an `artefact` existing under the repo. Any state path resolved outside `<​repo>/.gsd/` raises `GateRefused`; records are created with `O_EXCL` and updated by temp-file `fsync` + `os.replace`.
- `runner.py` selection: explicit `--tool` wins, then an exact first-token name, then scored selection. Below `suite_route.CONFIDENCE_THRESHOLD` it falls back to `workbook-select`; materially different rivals within `AMBIGUITY_MARGIN = 1` park for HITL. Programme-shaped prompts park only when a scope marker matches and total distinct markers reach `PROGRAMME_MARKER_THRESHOLD = 3`. A live same-tool non-terminal run refuses dispatch, serialized by an `flock` on `active.json`; `dry_run` persists and logs nothing.
- `session_steer.py` `steer()` validates policy bounds, plan unit ids/statuses, result statuses/attempts, override actions, and breaker state, raising `SteerError` on violation. `ok` accepts, `failed` within `max_retries` retries with `fresh_worker: True`, exhausted or parked units escalate, sequential mode blocks on earlier waves not in `ok`/`accepted`/`skipped`, pool mode blocks on same-tool predecessors and free slots. An open breaker or failure-ratio halt blocks new starts; a `resume` override against an open breaker is `refused`.
- `skill_chains.py` rejects unknown top/entry keys, missing required fields, duplicate ids, precedence ties at `(subcommand, invocation_point)`, duplicate skills, invalid `expected_output` fields, non-pstack or missing workbooks, and `verification_participating: true` with `failure_policy: "degrade"`. Chains are checked for cycles and `max_depth` at validation and again in `_expand` at runtime. `run_chain` re-checks `requires` (`goal`/`phase`), requires non-empty `expected_output` fields per skill, and maps failures through `_failure`, except `degrade` entries which continue and mark the envelope `partial`.

## Connections

- `runner.py` dynamically loads siblings `tool_registry`, `suite_route`, `superpowers_overlay` via `_load_sibling`; it writes run records under `.gsd/<​tool>/runs/`, claims under `.gsd/<​tool>/active.json`, and selection logs via `suite_route.append_selection_log` to `.gsd/_dispatch/selections.jsonl`. `_superpowers_skills` swallows `OverlayError` and returns `[]`.
- `session_steer.py` loads `memory_fabric` at import, and `suite_route`, `fanout_dispatch`, `workflow_stack` inside functions; `record()` publishes through `fabric.publish` with `kind: decision`, `explain()` reads via `fabric.query`.
- `skill_chains.py` lazily loads `superpowers_overlay`, reads `omp-plugin/registry/skill-chains.json` and `omp-plugin/registry/tools.json`, resolves `superpowers:<​id>` against overlay data plus `superpowers/skills/<​id>/SKILL.md`, `cursor:<​name|path>` against `plugins/*/skills/` and `gsd-core/skills/`, and workbooks under `plugins/pstack/.../playbooks/*.md`.

## Review notes

- `runner.py`: check any change to `TRANSITIONS`, `validate_verdict` evidence typing (the `type(...) is int` guard excludes `bool`), `_claim_active`/`_release_active` flock ordering, record-before-work-order persistence, `score_tool` bare-name `+5` suppression, and `near_miss` token normalisation against `tests/test_runner.py`-mirrored self-test cases.
- `session_steer.py`: check slot accounting (`pool_size - running`, decremented per start/retry), `_fresh_worker` single-slot reuse, `_blocker` wave comparison, override precedence over scoring but not breaker/policy validation, and `start`/`escalations`/verdict derivation in `steer()`.
- `skill_chains.py`: check precedence sorting and `skipped` reporting in `chosen_entries`, cycle/depth handling in both `_chain_checks` and `_expand`, `_cursor_skill_file` repo-containment and ambiguity, `_frontmatter` first-key-wins parsing, and that `degrade` never applies to verification-participating entries in either validation or `run_chain`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/runner.py`
- `omp-plugin/scripts/session_steer.py`
- `omp-plugin/scripts/skill_chains.py`
