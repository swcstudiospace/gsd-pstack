<!-- openwiki:v1 {"module":"omp-plugin/scripts (4/18)","sourcesHash":"3f43808014df5f6564582f4ef39271be163e6504f874264af41e1f33c00be114","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/conformance_harness.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py"]} -->
# omp-plugin/scripts (4/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Core tooling scripts for lifecycle conformance testing, contract validation, learning-driven document planning, and Cursor hand-off generation.

## Interface

- `omp-plugin/scripts/conformance_harness.py` exposes `main()` with `--self-test`, `--only`, `--report`, and `--keep-scratch`; `CASES` registers `REG-01`–`REG-30`, executed via `run_case()`, `Ctx`, `Tester`, `run_cli()`, and `tree_snapshot()`.
- `omp-plugin/scripts/continual_learning.py` exposes `plan_edits()`, `apply_proposed_edits()`, `run_plan()`, and `main()` with `--input`, `--agents-md`, and `--self-test`.
- `omp-plugin/scripts/core_contract.py` exposes `envelope()`, `validate_envelope()`, `module_outcome()`, `module_envelope()`, `failure_class_for_outcome()`, `route_for_failure()`, `find_secrets()`, `scan_paths()`, `redact()`, `scrub()`, and a CLI with `table`, `envelope`, and `scan` subcommands plus `--self-test`.
- `omp-plugin/scripts/cursor_brief.py` exposes `build()`, `parse_plan()`, `clean_lines()`, `neutralise()`, `redact()`, `extract_paths()`, `render_brief()`, `select_plan()`, and `main()` with `--root`, `--phase`, `--plan`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/conformance_harness.py` returns 0 when no case fails, 1 on any `FAIL`, 2 on usage or setup errors; `REG-19` and `REG-20` raise `NotRun`. Its cases assert exit codes, byte-identical records after refusals, duplicate detection, and idempotency; harness exceptions become `FAIL`.
- `omp-plugin/scripts/continual_learning.py` checks rows in order as `empty`, `unsourced`, `duplicate`, then `anchor-missing`; malformed shapes raise `ValueError` and the CLI returns 2, while skipped rows still return 0. `apply_proposed_edits()` raises `ValueError` if an anchor line is absent.
- `omp-plugin/scripts/core_contract.py` raises `ContractError` for invalid envelopes, unknown modules, exit codes, outcomes, or failure classes. `find_secrets()` reports kind, offset, length, and digest; `redact()` and `scrub()` mask iteratively up to 10 passes, returning `[redacted:unstable]` if unstable.
- `omp-plugin/scripts/cursor_brief.py` returns 0 on success, 1 when no phase or plan is found, 2 for invalid arguments, paths, symlinks, or oversized plans, and 3 when the brief is written without a Cursor surface. It drops instruction-like lines and redacts secret-shaped content before rendering.

## Connections

- `omp-plugin/scripts/conformance_harness.py` invokes `runner.py`, `agentic_verify.py`, and `fanout_dispatch.py` as subprocesses, loads `lifecycle_fsm.py` and `dispatch_events.py` in process, reads `omp-plugin/registry/tools.json`, and creates per-case temporary scratch trees.
- `omp-plugin/scripts/continual_learning.py` depends only on the standard library and consumes JSON containing `agents_md_text` and `learning_rows`, optionally overriding text from `--agents-md`.
- `omp-plugin/scripts/core_contract.py` depends only on the standard library and defines shared tables used by its own CLI.
- `omp-plugin/scripts/cursor_brief.py` imports `core_contract` and `fsio`, reads plans under `.planning/phases/`, and writes briefs under `.gsd/cursor-brief/` via `fsio.atomic_write()`.

## Review notes

- Check that changes to transition tables, exit codes, or verdict handling in the CLIs exercised by `omp-plugin/scripts/conformance_harness.py` keep the `REG-*` expectations and the harness model in `TRANSITIONS`, `STATES`, and `TERMINAL` aligned.
- Check that changes to `omp-plugin/scripts/continual_learning.py` preserve row-order precedence, counts in `counts`, and the invariant that applying a plan then re-planning yields no new edits.
- Check that changes to `MODULE_EXITS`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, or `SECRET_PATTERNS` in `omp-plugin/scripts/core_contract.py` remain consistent in `validate_envelope()` and do not echo matched secret values.
- Check that changes to `omp-plugin/scripts/cursor_brief.py` preserve symlink refusal, containment checks, size limits, deterministic rendering without timestamps, and counting of neutralised and redacted lines.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/conformance_harness.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
