<!-- openwiki:v1 {"module":"omp-plugin/scripts (19/20)","sourcesHash":"4ca285d8dab3e83b44b1eefd622fa4541d47219cb4f585b312e2ece3459414a8","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py","omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workflow_forensics.py","omp-plugin/scripts/workflow_stack.py"]} -->
# omp-plugin/scripts (19/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone `omp-plugin/scripts` utilities for work digests, workbook retrieval and synchronisation, workbook verification, workflow forensics, and workflow-stack circuit breaking.

## Interface

- `omp-plugin/scripts/work_digest.py`: exports `parse_events`, `build_digest`, `main`; CLI flags `--events-file`, `--root`, `--self-test`. Emits sorted JSON digest with `by_day`, `changed_files`, `completed`, `findings`, `source`.
- `omp-plugin/scripts/workbook_retrieval.py`: exports `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, `load_run_records`, `RETRIEVAL_FIXTURES`, `self_test`, `main`; CLI flags `--self-test`, `--repo`, `--brief`, `--forecast-report`.
- `omp-plugin/scripts/workbook_sync.py`: exports `Refusal`, `playbook_stem`, `load_registry`, `known_workbooks`, `entry_workbook`, `find_block`, `strip_block`, `render_block`, `apply_block`, `resolve`, `locate_context`, `read_context`, `write_atomic`, `sync`, `main`; CLI flags `--root`, `--phase`, `--workbook`, `--prompt`, `--registry`, `--self-test`.
- `omp-plugin/scripts/workbook_verifier.py`: exports `WorkbookError`, `VerdictError`, `DEFAULT_REGISTRY`, `DEFAULT_REPO_ROOT`, `discover_workbooks`, `resolve_workbook_path`, `run_workbook_checks`, `verify_and_complete`, `self_test`, `main`; CLI subcommand `discover ENTRY` and `--self-test`.
- `omp-plugin/scripts/workflow_forensics.py`: exports `ForensicsError`, `parse_events`, `check_root`, `main`; CLI flags `--root`, `--events-file`, `--self-test`. Emits `{anomalies, diagnosis}`.
- `omp-plugin/scripts/workflow_stack.py`: exports `StackError`, `validate_stack`, `load_stacks`, `build_plan`, `plan_stack`, `parse_time`, `format_time`, `initial_state`, `breaker_path`, `validate_breaker_state`, `load_breaker`, `save_breaker`, `check_breaker`, `validate_results`, `apply_results`, `self_test`, `main`; CLI subcommands `validate`, `list`, `plan`, `check`, `record`, `state`, plus `--self-test`.

## Contracts

- `omp-plugin/scripts/work_digest.py` rejects non-list payloads, missing or blank `sha`/`subject`, unparseable or non-existent dates, and non-list or non-string `files`; duplicate `sha` values keep the first occurrence. `build_digest` sorts by date, sha, subject, sorts and deduplicates files, and adds `empty_range` when no events remain. Exit codes are 0 for a non-empty digest, 1 for findings or unavailable `git log`, and 2 for usage or malformed input.
- `omp-plugin/scripts/workbook_retrieval.py` builds one document per tool with exactly one workbook, tokenises lowercase alphanumeric text, and blends cosine similarity with normalised match scores. `run_actual_seconds` returns `None` with fewer than two parseable timestamps; `forecast` clamps negative results to 0.0; `forecast_report` counts skipped records and reports mean absolute percentage error or `None`.
- `omp-plugin/scripts/workbook_sync.py` requires workbook names matching `^[a-z0-9][a-z0-9_-]{0,40}$`, phase arguments matching `^[0-9]{1,6}$`, and phase directories below `.planning/phases`. It replaces only a trailing begin/end block satisfying its line and ordering checks, otherwise appends; unchanged output produces no write. Exit codes are 0, 1 for missing phase directory, 2 for usage, symlink, or path violations, and 3 for degraded resolution.
- `omp-plugin/scripts/workbook_verifier.py` raises `WorkbookError` for missing, empty, or invalid workbook lists, workbook ids, check lists, or evidence files, and for missing resolved workbook paths. All checks run; exceptions count as failures. `verify_and_complete` operates on a gate-produced record copy and propagates `VerdictError`.
- `omp-plugin/scripts/workflow_forensics.py` raises `ForensicsError` for non-list events payloads and non-integer `seq` values, detects duplicate and missing sequence numbers, and reports only codes in `CODES`. `diagnosis` is always an empty list. Exit codes are 0, 1 for anomalies, and 2 for usage or malformed events.
- `omp-plugin/scripts/workflow_stack.py` validates stack schema, identifiers, step and lane uniqueness, registry tools, verification legs, resource paths and kinds, and breaker limits, rejecting booleans as integers. Breaker state is validated before load and save; `record` applies results only under a lock and only when admitted. Subcommand exit codes vary, including 3 when the breaker refuses admission.

## Connections

- All six files use the Python standard library; `omp-plugin/scripts/work_digest.py` invokes `git log --no-merges` via `subprocess` when no events file is supplied.
- `omp-plugin/scripts/workbook_retrieval.py` imports sibling `runner` and `tool_registry`, reads registry tools and run records below the repository `.gsd` tree.
- `omp-plugin/scripts/workbook_sync.py` imports sibling `fsio`, dynamically imports `suite_route.route_with_selection`, and reads `registry/tools.json` and `docs/workbook-routing.md` by default.
- `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` at import time and re-exports its `VerdictError`; it reads the registry JSON for name-based discovery.
- `omp-plugin/scripts/workflow_stack.py` lazily loads sibling `tool_registry.py` and `superpowers_overlay.py`, imports `fsio` for locking and atomic writes, and reads stack JSON, registry JSON, and breaker state files.

## Review notes

- Check deterministic ordering, deduplication, rounding, and JSON key handling when digest, retrieval, forensics, or plan output changes.
- Check date, timestamp, sequence, and timestamp-format validation, including boundary and malformed values, when parsers change.
- Check path resolution, symlink refusal, size limits, atomic-write behaviour, and byte preservation when workbook synchronisation or breaker persistence changes.
- Check that verifier checks all execute after failures, evidence is validated before execution, and the caller record remains unmodified on refusal paths.
- Check stack and lane validation against registry changes, resource kind-to-path matching, breaker threshold, cooldown, probe, and fail-fast result rules.
- Run each file's `--self-test` after changes; several self-tests exercise CLI exit codes through subprocesses against temporary fixtures.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/work_digest.py`
- `omp-plugin/scripts/workbook_retrieval.py`
- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workflow_forensics.py`
- `omp-plugin/scripts/workflow_stack.py`
