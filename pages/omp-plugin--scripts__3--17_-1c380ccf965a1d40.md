<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/17)","sourcesHash":"3f43808014df5f6564582f4ef39271be163e6504f874264af41e1f33c00be114","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/conformance_harness.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/core_contract.py","omp-plugin/scripts/cursor_brief.py"]} -->
# omp-plugin/scripts (3/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python tooling for lifecycle conformance testing, continual-learning edit planning, shared Core contracts, and deterministic Cursor hand-off briefs.

## Interface

- `omp-plugin/scripts/conformance_harness.py`: CLI entry `main()` with `--self-test`, `--only`, `--report`, and `--keep-scratch`; exports `CASES` (`REG-01`–`REG-30`), `run_case()`, `Ctx`, `Tester`, `run_cli()`, `tree_snapshot()`, `load_module()`, `canonical_event_json()`, and `forged_source_event()`. `Ctx` wraps invocations of the runner, agentic-verify, and fan-out CLIs.
- `omp-plugin/scripts/continual_learning.py`: `plan_edits(agents_md_text, learning_rows)`, `apply_proposed_edits()`, `run_plan()`, and CLI `main()` accepting `--input`, `--agents-md`, and `--self-test`. It returns a JSON plan and applies no edits itself.
- `omp-plugin/scripts/core_contract.py`: `envelope()`, `validate_envelope()`, `module_outcome()`, `module_envelope()`, `failure_class_for_outcome()`, `route_for_failure()`, `find_secrets()`, `scan_paths()`, `redact()`, and `scrub()`, plus tables `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, and `MODULE_EXITS`. CLI subcommands are `table`, `envelope`, and `scan`.
- `omp-plugin/scripts/cursor_brief.py`: `build()`, `parse_plan()`, `clean_lines()`, `neutralise()`, `redact()`, `extract_paths()`, `render_brief()`, `find_phase_dir()`, `select_plan()`, and CLI `main()` requiring `--root` and `--phase`, with optional `--plan` and `--self-test`.

## Contracts

- `omp-plugin/scripts/conformance_harness.py` exits `0` when no case fails, `1` on any `FAIL`, and `2` for unknown `--only` values or setup/report errors. `NotRun` produces `NOT-RUN` only for `REG-19`/`REG-20`; other exceptions become `FAIL`. Checks accumulate without aborting a case. CLI timeouts kill the process group, preserve captured output, and raise `TimeoutError`.
- `omp-plugin/scripts/continual_learning.py` processes rows in order and skips with `empty`, `unsourced`, `duplicate`, or `anchor-missing`. Non-object rows or non-string `fact`/`source_ref`/`anchor` raise `ValueError`; CLI malformed input, missing text, and I/O errors exit `2`, while skipped rows still exit `0`.
- `omp-plugin/scripts/core_contract.py` requires `schema_version == 1`, a non-empty `command`, an outcome in `OUTCOMES`, and a non-negative integer `exit_code`; exit `0` pairs only with `ok`, known commands must match `MODULE_EXITS`, and non-`ok` outcomes must pair with the mapped failure class. `find_secrets()` returns kind, offset, length, and digest prefix. `redact()`/`scrub()` iterate substitution up to ten times, returning `[redacted:unstable]` if the text never stabilises.
- `omp-plugin/scripts/cursor_brief.py` exits `0` on success, `1` when no phase directory or PLAN exists, `2` for invalid arguments or refused paths, and `3` when the brief is written without a Cursor surface. Plans are capped at 1 MiB, must resolve inside their phase directory with `.md` suffix, and symlinked path components are refused. Output goes under `.gsd/cursor-brief/` via `fsio.atomic_write`.

## Connections

- `omp-plugin/scripts/conformance_harness.py` depends on `runner.py`, `agentic_verify.py`, `fanout_dispatch.py`, `lifecycle_fsm.py`, `dispatch_events.py`, and `registry/tools.json`, driving them through subprocesses and in-process module loads.
- `omp-plugin/scripts/core_contract.py` is imported by `omp-plugin/scripts/cursor_brief.py`, which also imports `fsio`.
- `omp-plugin/scripts/continual_learning.py` depends only on the standard library and caller-supplied JSON or `--agents-md` file content.

## Review notes

- Check that any lifecycle change updates the harness expectation model `TRANSITIONS`/`LEGAL_EDGES` and `REG-15` drift checks consistently.
- Check exit-code changes against `MODULE_EXITS`, `validate_envelope()`, and the per-case expectations in `REG-01`–`REG-30`.
- Check new secret patterns or redaction rules for replacement-created matches and non-stabilising text.
- Check path handling in `cursor_brief.py` and the playbook planting in `conformance_harness.py` for symlink, containment, and scratch-isolation regressions.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/conformance_harness.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/core_contract.py`
- `omp-plugin/scripts/cursor_brief.py`
