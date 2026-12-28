<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/17)","sourcesHash":"6b2286b63931fb091143f8524ec26413ff3f32be82bb4f17a5f9dce949d9d67b","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/cli_agent_lint.py","omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py","omp-plugin/scripts/continual_learning.py"]} -->
# omp-plugin/scripts (2/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This directory holds standalone Python CLI scripts for scheduling, packet validation, queueing, linting, and inventory that produce deterministic output and include built-in self-tests.

## Interface

- `omp-plugin/scripts/budget_schedule.py`: `decide(request, coefficients)`, `record_deferral(path, decision)`, `schedule(request, coefficients, deferrals)`, and `main()` with `--request`, `--history`, `--coefficients`, `--deferrals`, and `--self-test`.
- `omp-plugin/scripts/canvas_packet.py`: `validate_packet(data)` (also exposed as `normalize_packet` and `normalise_packet`), `find_dangling_refs(packet)`, `build_packet(data)`, `skill_fields(text)`, `check_duplicate_surface(repo)`, and `main()` with `--packet-file`, `--out`, `--repo`, `--check-duplicate-surface`, and `--self-test`.
- `omp-plugin/scripts/capture_queue.py`: `resolve_store(repo, file_arg)`, `load_raw(path)`, `fold(records)`, `load_records(path)`, `next_id(records)`, `append_record(path, record)`, `add_record()`, `transition()`, `promote_record()`, `close_record()`, `list_records()`, and a CLI with `add`, `list`, `promote`, and `close` subcommands.
- `omp-plugin/scripts/catalog_lint.py`: `parse_catalog(text)`, `parse_skill(text)`, `parse_route(text)`, `parse_route_table_py(text)`, `parse_route_table_ts(text)`, `twin_parity_diffs(py_table, ts_table)`, `parse_route_all(text)`, `registry_diffs(root, catalog_entries, route_text, catalog_text)`, `lint_repo(root)`, `write_trio(root, ...)`, and `main()` with `--repo` and `--self-test`.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text(text)`, `lint_targets(targets, exit_codes)`, `parse_input_text(raw, source)`, and `main()` with repeatable `--input` and `--help-file`, plus `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/code_quality.py`: `Violation` named tuple, `check_python(path, text)`, `check_web(path, text)`, `scan(targets)`, and `main()` taking optional paths and `--self-test`.
- `omp-plugin/scripts/codebase_inventory.py`: `inventory(root)`, and `main()` with `--root` and `--self-test`.
- `omp-plugin/scripts/continual_learning.py`: `plan_edits(agents_md_text, learning_rows)`, `apply_proposed_edits(agents_md_text, proposed_edits)`, `run_plan(agents_md_text, learning_rows)`, and `main()` with `--input`, `--agents-md`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/budget_schedule.py`: `decide` returns `scheduled` when the forecast is `<​=` the budget and `deferred` otherwise, always with a formatted `reason`; `schedule` calls `record_deferral` only for deferred decisions when a deferral path is given, and `record_deferral` appends one JSON line after creating parent directories. `main` returns `2` when `--request` or both coefficient sources are missing, and `0` after printing the decision.
- `omp-plugin/scripts/canvas_packet.py`: `validate_packet` raises `ValueError` for non-object packets, unknown keys at any level, bad kinds, bad paths, duplicate paths with different summaries, and invalid comment lines; normalised packets have sorted files, sorted de-duplicated comments with lower-cased severities, and no `findings` key unless `build_packet` adds a dangling-ref finding. `main` returns `2` on `OSError`/`ValueError`/`JSONDecodeError`, `1` when findings exist, and `0` otherwise.
- `omp-plugin/scripts/capture_queue.py`: the store is append-only; `fold` keeps the last record per `id` and sorts with a numeric-aware key; `next_id` derives `S-%04d` from the largest matching suffix. `add_record` raises `ValueError` for empty text or unknown `kind`; `transition` raises `KeyError` for unknown ids and `ValueError` for non-`open` records, appending nothing in either case. `main` maps those to exit `2`.
- `omp-plugin/scripts/catalog_lint.py`: `lint_repo` returns `2` when any of the five checked files is missing, `1` for trio drift, twin drift, twin parse errors, or registry drift, and `0` with three OK lines otherwise. Twin parity compares entry order and fields, pattern pairs, priority order, and threshold.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text` emits warnings for missing `--json`, `--dry-run`, examples, stdin, or idempotency mentions, and a blocker only when a non-negated line matches an interactive-default pattern. `lint_targets` merges findings by id, sorts them, and counts blockers and warnings. `main` returns `1` only when a blocker exists and `2` on input errors.
- `omp-plugin/scripts/code_quality.py`: Python checks are AST-based and report `parse-error` for syntax errors; allow markers apply only to named rules on the same or preceding line. `scan` skips `__pycache__` and `.git` during directory walks and only collects `.py`, `.js`, and `.html` files. `main` returns `1` when violations exist and `2` on missing paths or I/O errors.
- `omp-plugin/scripts/codebase_inventory.py`: `inventory` prunes `.git` directories, lists submodule directories without descending, never follows symlinked directories, and emits sorted `files`, `findings`, `submodules`, and `symlinks` with `by_ext` and `totals`. `main` returns `1` when findings are present and `2` when `--root` is missing or not a directory.
- `omp-plugin/scripts/continual_learning.py`: `plan_edits` processes rows in order, skipping `empty`, then `unsourced`, then `duplicate`, then `anchor-missing`, and raises `ValueError` for malformed row fields. Proposed edits set `new_text` to the anchor line plus `- {fact}`. `main` returns `2` on `OSError` or `ValueError`.

## Connections

- `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval` for `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and loads `tool_registry.py` from its own directory via `importlib`.
- `omp-plugin/scripts/capture_queue.py` uses `fcntl` when available for an exclusive lock on a `.lock` sidecar during read-modify-append operations, and degrades to no locking when `fcntl` is unavailable.
- `omp-plugin/scripts/canvas_packet.py`, `omp-plugin/scripts/cli_agent_lint.py`, `omp-plugin/scripts/code_quality.py`, `omp-plugin/scripts/codebase_inventory.py`, and `omp-plugin/scripts/continual_learning.py` import only the standard library in the shown code; `cli_agent_lint.py` and `codebase_inventory.py` self-tests invoke sibling scripts via `subprocess`.

## Review notes

- Check exit-code changes against callers: several scripts treat findings or deferrals as exit `1` or `0`, while malformed input, missing files, and unknown ids are exit `2`.
- Check ordering and de-duplication: normalised packets, folded queue records, lint findings, and inventory lists all rely on explicit sort keys.
- Check path handling: POSIX normalisation in `omp-plugin/scripts/canvas_packet.py`, repo-relative resolution in `omp-plugin/scripts/capture_queue.py` and `omp-plugin/scripts/catalog_lint.py`, and escaping/loop symlink detection in `omp-plugin/scripts/codebase_inventory.py` are behaviour-defining.
- Check marker and negation logic carefully: allow markers in `omp-plugin/scripts/code_quality.py` and negated interactive mentions in `omp-plugin/scripts/cli_agent_lint.py` suppress findings only in narrow conditions.
- Check self-tests when changing fixtures: several verify byte-identical files after refused operations, round-trip idempotence, or exact sorted output.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/cli_agent_lint.py`
- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
- `omp-plugin/scripts/continual_learning.py`
