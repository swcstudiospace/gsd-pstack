<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/17)","sourcesHash":"6a9d991c9ee2a5074601ede6f607fe953597727e3a799a37bae9c46ea3efb404","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/poteto_explain.py","omp-plugin/scripts/poteto_flow.py","omp-plugin/scripts/pr_merge.py","omp-plugin/scripts/pr_tidy_check.py","omp-plugin/scripts/preflight.py"]} -->
# omp-plugin/scripts (10/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the read-only explanation, phase orchestration, PR merge policy, PR reviewability check, and preflight gate for `/gsd-poteto`.

## Interface

- `omp-plugin/scripts/poteto_explain.py`: `main(argv)` and `--self-test` are CLI entry points; `explain(root, registry, prompt, phase, tool, require_lifecycle)` returns `(exit_code, payload)`; helpers are `validate_name`, `validate_phase`, `validate_prompt`, `workbook_decision`, `selection_view`, `lifecycle_decision`, and `dumps`.
- `omp-plugin/scripts/poteto_flow.py`: CLI subcommands `status`, `run`, and `report`; programmatic entry points are `run(...)`, `status(root)`, `report_worker(root, phase_key)`, `discover_phases(root)`, `load_state(root)`, `save_state(root, state)`, and `sync_items(...)`.
- `omp-plugin/scripts/pr_merge.py`: CLI subcommands `branch`, `evaluate`, and `body`, plus `--self-test`; exported functions include `branch_name`, `evaluate`, `render_pr_body`, `validate_bypass`, `bypass_applies`, `ensure_pr`, `merge_pr`, `recover_protection`, `clear_intent`, `open_intents`, `load_state`, `save_state`, `append_audit`, and `redact`.
- `omp-plugin/scripts/pr_tidy_check.py`: CLI requires `--input` unless `--self-test` is given; exported functions are `check_pr`, `validate_pr`, `is_generated`, `is_test`, and `is_source`.
- `omp-plugin/scripts/preflight.py`: CLI subcommand `check` and `--self-test`; exported functions are `check_root`, `parse_roadmap_phases`, and `validate_env_names`.

## Contracts

- `omp-plugin/scripts/poteto_explain.py` sets `sys.dont_write_bytecode`, always emits `would_write: []`, calls selection with `dry_run=True`, validates `--tool` against `^[a-z0-9][a-z0-9_-]{0,40}$` plus registry membership, validates `--phase` against `^[0-9]{1,3}(\.[0-9]{1,3})?$`, rejects NUL/empty/over-4000-char prompts, and returns exits 0, 1 for parked/inconsistent, 2 for usage, 3 for degraded lifecycle.
- `omp-plugin/scripts/poteto_flow.py` validates state schema, derives phase status from the phase graph in `_overlay`, requires a passing verification gate or a digest-matching accepted HITL risk to land a phase, holds phases as `awaiting_worker` when no worker callable/report exists, and uses exits 0, 1, 2, 3, and 5.
- `omp-plugin/scripts/pr_merge.py` validates keys with `^[a-z0-9][a-z0-9._-]{0,60}$`, caps branch names at 100 chars, requires a 40-hex head SHA and green required checks on that exact SHA, restricts bypasses to the Muse check scoped to `branch:<​head_ref>`, and persists protection intents until restoration is verified by snapshot comparison.
- `omp-plugin/scripts/pr_tidy_check.py` rejects non-object fixtures, missing keys, blank paths, booleans-as-ints, and negative counts; blockers are file/diff ceilings (defaults 20 and 400), generated-only diffs, and source changes without test changes; other findings are warnings; exits are 0, 1, and 2.
- `omp-plugin/scripts/preflight.py` checks roadmap, state, registry, credentials, `gh` resolution, and optionally clean worktree; credential checks report names only; failure returns exit 1 and bad root/env names raise `PreflightError` for exit 2.

## Connections

- `omp-plugin/scripts/poteto_explain.py` loads sibling `runner` by path, reuses its `tool_registry` and `suite_route`, and optionally loads `lifecycle_next.py` beside it.
- `omp-plugin/scripts/poteto_flow.py` loads by path `core_contract.py`, `preflight.py`, `phase_loop.py`, `agentic_verify.py`, `hitl_queue.py`, `phase_graph.py`, `issue_sync.py`, `pr_merge.py`, and several `substrate_*.py` modules; it imports `fsio` directly and receives worker, Linear, Notion, PR, and guard clients through `context`.
- `omp-plugin/scripts/pr_merge.py` depends on `core_contract` and `fsio`, and on injected `PRClient` and `ProtectionGuard` protocol implementations; it writes state under `.gsd/_pr/` and audit records to `audit.jsonl`.
- `omp-plugin/scripts/pr_tidy_check.py` uses only stdlib modules and operates on an in-memory fixture dict.
- `omp-plugin/scripts/preflight.py` loads `skill_chains.py` by path and reads `.planning/ROADMAP.md`, `.planning/STATE.md`, and `omp-plugin/registry/tools.json`.

## Review notes

- Check that `omp-plugin/scripts/poteto_explain.py` still passes `dry_run=True`, keeps `would_write` empty, converts decimal `--phase` to its integer parent before calling lifecycle `select`, and never interpolates prompt text into paths or commands.
- Check that `omp-plugin/scripts/poteto_flow.py` preserves lock handling, graph-derived status, digest checks on accepted risk and replay, point-once dispatch records, and substrate/HITL seams that return blocked exits.
- Check that `omp-plugin/scripts/pr_merge.py` still binds merge to the evaluated head SHA, validates bypass scope and keys, restores protection in `finally`, and leaves intents open on restore failure.
- Check that `omp-plugin/scripts/pr_tidy_check.py` keeps case-insensitive path classification, sorted findings, exact counts, and the blocker/warning exit split.
- Check that `omp-plugin/scripts/preflight.py` keeps all checks read-only except the optional `git status` subprocess, truncates details, and never prints credential values.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/poteto_explain.py`
- `omp-plugin/scripts/poteto_flow.py`
- `omp-plugin/scripts/pr_merge.py`
- `omp-plugin/scripts/pr_tidy_check.py`
- `omp-plugin/scripts/preflight.py`
