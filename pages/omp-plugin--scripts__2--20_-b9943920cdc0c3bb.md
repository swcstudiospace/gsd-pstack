<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/20)","sourcesHash":"0b497b39a5cb908ef97ca3f17ae1c9ae99106a8036385d5cdb542130901f0842","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/circuit_breaker.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone command-line utilities for budget scheduling, canvas-packet validation, an append-only capture queue, cross-file drift checks, tool-call circuit breaking, and CLI help-text linting.

## Interface

- `omp-plugin/scripts/budget_schedule.py` exports `decide`, `record_deferral`, `schedule`, `self_test`, and `main`; `main` reads `--request` plus `--coefficients` or `--history`, and `schedule` calls `decide` and conditionally `record_deferral`.
- `omp-plugin/scripts/canvas_packet.py` exports `validate_packet` with aliases `normalize_packet` and `normalise_packet`, plus `find_dangling_refs`, `build_packet`, `skill_fields`, `check_duplicate_surface`, and `main`; `main` reads a packet from `--packet-file` or stdin, or runs `--check-duplicate-surface`.
- `omp-plugin/scripts/capture_queue.py` exports `resolve_store`, `load_raw`, `fold`, `load_records`, `next_id`, `append_record`, `add_record`, `transition`, `promote_record`, `close_record`, and `list_records`; its `main` dispatches the `add`, `list`, `promote`, and `close` subcommands.
- `omp-plugin/scripts/catalog_lint.py` exports `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_table_py`, `parse_route_table_ts`, `twin_parity_diffs`, `parse_route_all`, `registry_diffs`, `lint_repo`, `write_trio`, `self_test`, and `main`; `lint_repo` is the entry `main` calls for a repository root.
- `omp-plugin/scripts/circuit_breaker.py` declares `__all__` as `BreakerOpen`, `CircuitBreaker`, `fault_inject`, `self_test`, and `main`; `CircuitBreaker.call` wraps a callable and `snapshot` returns state and a copy of the cycle log.
- `omp-plugin/scripts/cli_agent_lint.py` exports `lint_text`, `lint_targets`, and `parse_input_text`; `main` merges `--input`, `--help-file`, and stdin targets into one `lint_targets` result.

## Contracts

- `omp-plugin/scripts/budget_schedule.py`: `decide` returns `scheduled` when the forecast is `<​= budget_seconds`, otherwise `deferred` with a reason containing forecast, budget, and overage; `record_deferral` appends one JSON line and adds `deferred_at`; `schedule` records only deferred decisions and only when a deferrals path is given; `main` returns 2 without `--request` or without coefficients/history, and 0 after printing a decision.
- `omp-plugin/scripts/canvas_packet.py`: `validate_packet` raises `ValueError` for non-object packets, unknown keys at any level, bad kinds, bad paths, duplicate paths with different summaries, and non-positive or non-integer comment lines; paths are POSIX-normalised, strings stripped, severity lower-cased, files and comments sorted and de-duplicated; `build_packet` adds a `canvas/dangling-ref` finding instead of raising for unresolved comment files; `main` returns 2 on input errors with an error object on stderr, 1 when findings exist, otherwise 0.
- `omp-plugin/scripts/capture_queue.py`: `add_record` raises `ValueError` for empty text or a kind outside `KINDS`; `transition` raises `KeyError` for unknown ids and `ValueError` for non-`open` records, appending nothing in either case; status changes append a new record version and `fold` keeps the last version per id; `main` maps `KeyError`/`ValueError` to exit 2.
- `omp-plugin/scripts/catalog_lint.py`: `lint_repo` returns 2 listing missing files, 1 for trio drift, twin drift, or registry drift, and 0 only after all three checks pass; the trio comparison excludes the named non-entry headings and the `lifecycle`/`fallback` route entries, while twin parity has no exclusions.
- `omp-plugin/scripts/circuit_breaker.py`: the constructor raises `ValueError` for an empty name, a non-integer or `<​ 1` threshold, or a non-finite or negative reset; `call` raises `BreakerOpen` without invoking the callable while open before reset elapses or while a half-open trial is in flight; trial success closes and resets the counter, trial failure re-opens, and non-trial completions are ignored when the breaker has left `CLOSED`.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text` emits warnings for missing `--json`, `--dry-run`, examples, stdin, and idempotency mentions, and a blocker only for a non-negated interactive-default line; `main` returns 1 only when a blocker exists, 2 on input errors, and 0 otherwise.

## Connections

- `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval` for `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- `omp-plugin/scripts/canvas_packet.py` reads the two paths in `SURFACE_PATHS` under a repository root for the duplicate-surface check and otherwise reads only its packet input.
- `omp-plugin/scripts/capture_queue.py` defaults to `.gsd/capture-queue/seeds.jsonl` under `--repo`, uses an adjacent `.lock` sidecar when `fcntl` is importable, and otherwise proceeds without locking.
- `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and loads `tool_registry.py` from its own directory by file path.
- `omp-plugin/scripts/circuit_breaker.py` and `omp-plugin/scripts/cli_agent_lint.py` use only the standard library; the latter lints captured text and its self-test invokes sibling scripts' `--help` via `subprocess`.

## Review notes

- Check any change to threshold, rounding, or comparison operators in `omp-plugin/scripts/budget_schedule.py` against both branches of `decide`, and confirm scheduled runs still write nothing.
- Check normalisation changes in `omp-plugin/scripts/canvas_packet.py` for round-trip idempotence, null-line comment ordering, and continued rejection of unknown keys.
- Check `omp-plugin/scripts/capture_queue.py` for append-only behaviour: verify failed transitions leave the file byte-identical and id allocation still scans raw, unfolded lines.
- Check `omp-plugin/scripts/catalog_lint.py` parsers against drift in any one of the five sources, including pattern tuples, `PRIORITY`, and `CONFIDENCE_THRESHOLD` in the twin comparison.
- Check `omp-plugin/scripts/circuit_breaker.py` for the single-trial reservation being released on every exception type, including `BaseException`.
- Check `omp-plugin/scripts/cli_agent_lint.py` rule or negation changes against the blocker/warning split and the sorted, de-duplicated exit-code echo.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/circuit_breaker.py`
- `omp-plugin/scripts/cli_agent_lint.py`
