<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/19)","sourcesHash":"0b497b39a5cb908ef97ca3f17ae1c9ae99106a8036385d5cdb542130901f0842","sourceSha":"86dbff615b36c6489c6da997a056999f7d01cd0e","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/circuit_breaker.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a collection of standalone Python command-line utilities for scheduling, packet validation, queue storage, drift checking, failure protection, and CLI help linting.

## Interface

- `omp-plugin/scripts/budget_schedule.py` exports `decide(request, coefficients)`, `record_deferral(path, decision)`, `schedule(request, coefficients, deferrals)`, `self_test()`, and `main()`; `main` accepts `--self-test`, `--request`, `--history`, `--coefficients`, and `--deferrals`.
- `omp-plugin/scripts/canvas_packet.py` exports `validate_packet(data)` with aliases `normalize_packet` and `normalise_packet`, plus `find_dangling_refs(packet)`, `build_packet(data)`, `skill_fields(text)`, `check_duplicate_surface(repo)`, and `main()`; `main` accepts `--repo`, `--packet-file`, `--out`, `--check-duplicate-surface`, and `--self-test`.
- `omp-plugin/scripts/capture_queue.py` exports `resolve_store(repo, file_arg)`, `load_raw(path)`, `fold(records)`, `load_records(path)`, `next_id(records)`, `append_record(path, record)`, `add_record()`, `transition()`, `promote_record()`, `close_record()`, and `list_records()`; `main` provides `add`, `list`, `promote`, and `close` subcommands with `--repo`, `--file`, `--json`, and `--self-test`.
- `omp-plugin/scripts/catalog_lint.py` exports `parse_catalog(text)`, `parse_skill(text)`, `parse_route(text)`, `parse_route_table_py(text)`, `parse_route_table_ts(text)`, `twin_parity_diffs(py_table, ts_table)`, `parse_route_all(text)`, `registry_diffs()`, `lint_repo(root)`, and `main()` with `--repo` and `--self-test`.
- `omp-plugin/scripts/circuit_breaker.py` exports `BreakerOpen`, `CircuitBreaker` with `call(fn, *args, **kwargs)` and `snapshot()`, `fault_inject()`, `self_test()`, and `main()` with `--self-test`, `--fault-inject`, and `--out`.
- `omp-plugin/scripts/cli_agent_lint.py` exports `lint_text(text)`, `lint_targets(targets, exit_codes)`, `parse_input_text(raw, source)`, and `main()` with `--input`, `--help-file`, `--json`, `--dry-run`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/budget_schedule.py`: `decide` returns `scheduled` when the forecast is less than or equal to the budget, otherwise `deferred` with a reason naming forecast, budget, and overage; `record_deferral` appends one JSON line with `deferred_at`; `schedule` only records when deferred and a path is given; exit codes are 0 for a decision, 1 for self-test failure, and 2 for usage error.
- `omp-plugin/scripts/canvas_packet.py`: unknown keys at packet, file, and comment level raise `ValueError`; paths are stripped, backslash-converted, and POSIX-normalised; files are sorted and de-duplicated, rejecting the same path with different summaries; comments require a positive integer or null `line`, are lower-cased on `severity`, de-duplicated, and sorted with null lines last; dangling comment refs add a `canvas/dangling-ref` finding and exit 1 while still emitting the packet; malformed input exits 2 with an error object on stderr.
- `omp-plugin/scripts/capture_queue.py`: the store is append-only JSON lines; `fold` keeps the last version per `id` sorted in numeric-aware order; ids are `S-%04d` from the largest existing numeric suffix; `add_record` rejects empty text and kinds outside `note|backlog|seed`; `transition` raises `KeyError` for unknown ids and `ValueError` for non-open records, appending nothing in either case; `main` maps those to exit 2.
- `omp-plugin/scripts/catalog_lint.py`: `lint_repo` returns 2 when any checked file is missing, 1 for trio drift, twin drift, or registry drift, and 0 only when all checks pass; excluded headings and router entries are defined by `NON_ENTRY_HEADINGS` and `ROUTE_EXCLUDED`, while twin parity has no exclusions.
- `omp-plugin/scripts/circuit_breaker.py`: the constructor rejects empty names, non-integer or sub-1 thresholds, and non-finite or negative reset values; `OPEN` raises `BreakerOpen` without calling the function until `reset_seconds` elapse; `HALF_OPEN` admits exactly one trial under a lock, clearing the reservation on any `BaseException`; non-trial completions in a changed state are ignored.
- `omp-plugin/scripts/cli_agent_lint.py`: only `cli/interactive-default` is a blocker, detected per line unless a negation appears on that line; the other five rules are warnings; malformed or missing input exits 2, blockers exit 1, otherwise 0.

## Connections

- `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and calls `workbook_retrieval.forecast`, `run_actual_seconds`, `run_shape`, and `fit_cost_model`.
- `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and loads `tool_registry.py` from its own directory at runtime via `importlib`.
- `omp-plugin/scripts/canvas_packet.py` reads the two `SKILL.md` surfaces listed in `SURFACE_PATHS` for duplicate-surface checks and reads packets from stdin or file.
- `omp-plugin/scripts/capture_queue.py` uses `fcntl` flock on a `.lock` sidecar when available and defaults to `.gsd/capture-queue/seeds.jsonl` under the repo.
- `omp-plugin/scripts/cli_agent_lint.py` reads only captured text from files or stdin; its self-test invokes sibling scripts' `--help` via `subprocess`.
- All six files otherwise use only the Python standard library.

## Review notes

- Check changes to exit codes, sorted output, and de-duplication in `omp-plugin/scripts/canvas_packet.py` and `omp-plugin/scripts/cli_agent_lint.py`, since callers depend on deterministic JSON.
- Check that any new field in `omp-plugin/scripts/capture_queue.py` preserves append-only writes, last-version folding, and the byte-identical file guarantee on refused transitions.
- Check twin-parity parsing in `omp-plugin/scripts/catalog_lint.py` against both router tables in full, including patterns, `PRIORITY`, and `CONFIDENCE_THRESHOLD`, not only entry names.
- Check lock scope and trial-reservation clearing in `omp-plugin/scripts/circuit_breaker.py` for concurrent and exceptional exits.
- Check that `omp-plugin/scripts/budget_schedule.py` still records deferrals only for deferred decisions and prints decisions on both outcomes.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/circuit_breaker.py`
- `omp-plugin/scripts/cli_agent_lint.py`
