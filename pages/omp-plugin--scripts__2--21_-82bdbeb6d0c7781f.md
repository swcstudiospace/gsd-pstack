<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/21)","sourcesHash":"0b497b39a5cb908ef97ca3f17ae1c9ae99106a8036385d5cdb542130901f0842","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/circuit_breaker.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains standalone Python utilities for scheduling, packet validation, capture storage, catalogue drift checks, circuit breaking, and CLI help linting.

## Interface

- `omp-plugin/scripts/budget_schedule.py`: `decide(request, coefficients)`, `record_deferral(path, decision)`, `schedule(request, coefficients, deferrals)`, `self_test()`, and `main(argv)`. Its CLI accepts `--self-test`, `--request`, `--history`, `--coefficients`, and `--deferrals`; within the shown code, `main()` calls `schedule()`, which calls `decide()` and conditionally `record_deferral()`.
- `omp-plugin/scripts/canvas_packet.py`: `validate_packet(data)` with aliases `normalize_packet` and `normalise_packet`, `find_dangling_refs(packet)`, `build_packet(data)`, `skill_fields(text)`, `check_duplicate_surface(repo)`, and `main(argv)`. Its CLI accepts `--repo`, `--packet-file`, `--out`, `--check-duplicate-surface`, and `--self-test`, reading packet JSON from a file or stdin.
- `omp-plugin/scripts/capture_queue.py`: `resolve_store(repo, file_arg)`, `load_raw(path)`, `fold(records)`, `load_records(path)`, `next_id(records)`, `append_record(path, record)`, `add_record(...)`, `transition(...)`, `promote_record(...)`, `close_record(...)`, `list_records(...)`, and `main(argv)` with `add`, `list`, `promote`, and `close` subcommands.
- `omp-plugin/scripts/catalog_lint.py`: `parse_catalog(text)`, `parse_skill(text)`, `parse_route(text)`, `parse_route_table_py(text)`, `parse_route_table_ts(text)`, `twin_parity_diffs(py_table, ts_table)`, `registry_diffs(...)`, `lint_repo(root)`, `write_trio(...)`, `self_test()`, and `main(argv)` with `--repo` and `--self-test`.
- `omp-plugin/scripts/circuit_breaker.py`: exports `BreakerOpen`, `CircuitBreaker`, `fault_inject`, `self_test`, and `main` via `__all__`. `CircuitBreaker` provides `call(fn, *args, **kwargs)` and `snapshot()`; the CLI accepts `--self-test`, `--fault-inject`, and `--out`.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text(text)`, `lint_targets(targets, exit_codes)`, `parse_input_text(raw, source)`, and `main(argv)`. Its CLI accepts repeatable `--input` and `--help-file`, plus `--json`, `--dry-run`, and `--self-test`, falling back to stdin when no file input is supplied.

## Contracts

- `omp-plugin/scripts/budget_schedule.py`: `decide()` returns `scheduled` when `workbook_retrieval.forecast(...) <​= budget_seconds`, otherwise `deferred` with forecast, budget, and overage in `reason`; `forecast_seconds` is rounded to three decimals. `schedule()` appends a deferral only when the decision is `deferred` and a deferral path is not `None`; the appended record adds `deferred_at`. `main()` returns `2` when `--request` is missing or when neither `--coefficients` nor `--history` is given, otherwise `0`.
- `omp-plugin/scripts/canvas_packet.py`: validation rejects non-object packets, unknown keys at packet, file, and comment levels, empty or blank required strings, invalid `kind`, duplicate file paths with different summaries, and comment `line` values that are not `null` or a positive integer, raising `ValueError`. Normalisation strips strings, converts backslashes in paths to `/`, POSIX-normalises paths, lowercases comment `severity`, de-duplicates exact files/comments, sorts files by `path`, and sorts comments by file, line with `null` last, severity, then body. `build_packet()` adds a `canvas/dangling-ref` finding when comment files are absent from `files`; `main()` returns `2` for `OSError`, `ValueError`, or JSON decode failures with an error object on stderr, `1` when findings are present, otherwise `0`.
- `omp-plugin/scripts/capture_queue.py`: store lines must be JSON objects with a string `id`; malformed lines raise `ValueError` naming path and line number. `fold()` keeps the last record per `id` and sorts by numeric-aware ID order; `next_id()` returns `S-%04d` after the largest matching numeric suffix. `add_record()` rejects empty text and kinds outside `note|backlog|seed`. `transition()` raises `KeyError` for an unknown ID and `ValueError` when the current status is not `open`, appending nothing in those paths shown. `promote_record()` and `close_record()` reject empty reference/value arguments.
- `omp-plugin/scripts/catalog_lint.py`: `lint_repo()` returns `2` listing missing files when any of the catalogue, skill, Python router, TypeScript router, or registry paths is absent. It returns `1` when the three entry sets differ, when Python/TypeScript router tables differ in entries, `shape`, `workbook`, `done_check`, `patterns`, `PRIORITY`, or `CONFIDENCE_THRESHOLD`, or when registry checks produce differences; otherwise `0`. `parse_route_table_py()` raises `ValueError` when no `_ENTRIES` assignment is found; the TypeScript scanners raise `ValueError` on unbalanced blocks, unterminated strings, or malformed pattern pairs.
- `omp-plugin/scripts/circuit_breaker.py`: the constructor raises `ValueError` for an empty or non-string name, a Boolean or non-integer threshold, a threshold below `1`, or a Boolean, non-numeric, non-finite, or negative `reset_seconds`. `call()` raises `BreakerOpen` while open before the reset interval and while a half-open trial is in flight; a trial success closes the breaker and resets failures, a trial failure re-opens it, and non-trial completions in a changed state do not reset or advance state. Successes in the closed state reset `consecutive_failures`; failures increment it and open the breaker at the threshold. `snapshot()` returns copied cycle-log entries.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text()` emits warnings for missing JSON, dry-run, examples, stdin, and idempotency signals, and a blocker for an interactive default on a non-negated line. `lint_targets()` merges findings by ID, sorts target names, counts blockers and warnings, and de-duplicates exit codes. `main()` returns `2` on input errors, `1` when at least one blocker exists, otherwise `0`.

## Connections

All shown modules use the Python standard library. `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval`, calling `forecast`, `run_actual_seconds`, `run_shape`, and `fit_cost_model`. `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and dynamically loads `tool_registry.py` from its own directory to call `validate_registry(data)`. `omp-plugin/scripts/canvas_packet.py` reads the two paths in `SURFACE_PATHS` under a supplied repo root when `--check-duplicate-surface` is used. `omp-plugin/scripts/capture_queue.py` uses `fcntl.flock` on a `<​store>.lock` sidecar when `fcntl` is importable and appends JSON lines to the resolved store path. `omp-plugin/scripts/circuit_breaker.py` defaults its clock to `time.monotonic`; its bookkeeping uses `threading.Lock`, while the protected callable runs outside that lock. `omp-plugin/scripts/cli_agent_lint.py` reads only supplied files or stdin during linting; only its self-test invokes sibling scripts with `subprocess`.

## Review notes

- Check exit-code changes against callers' expectations: several CLIs treat findings, deferrals, or drift as non-zero or zero outcomes that are distinct from usage/input failures.
- For `omp-plugin/scripts/capture_queue.py`, verify any new status, field, or ID form against `fold()`, `next_id()`, sorting, the append-only write path, and refusals for unknown or already-closed IDs.
- For `omp-plugin/scripts/circuit_breaker.py`, test admission, trial reservation, `BaseException` exits, stale non-trial completions, and snapshot copying together, because state is decided from both admission context and current state.
- For `omp-plugin/scripts/catalog_lint.py`, test the Python and TypeScript table parsers on escaped strings, nested brackets, pattern pairs, and missing assignments; the TypeScript side is scanned by hand-written code rather than parsed by a TypeScript parser.
- For `omp-plugin/scripts/canvas_packet.py`, preserve unknown-key rejection, duplicate-with-different-summary rejection, sorting, de-duplication, and the recomputation of input `findings`, since round-tripping a clean packet is checked for equality in the self-test.
- For `omp-plugin/scripts/budget_schedule.py` and `omp-plugin/scripts/cli_agent_lint.py`, keep output shapes stable: budget decisions carry `run`, `forecast_seconds`, `budget_seconds`, `decision`, and `reason`; CLI lint output carries `findings` and `counts` with sorted, de-duplicated values.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/circuit_breaker.py`
- `omp-plugin/scripts/cli_agent_lint.py`
