<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/19)","sourcesHash":"aaa70636308e1006a0cd345bff55d182e0076fbe3bccade64d331378df4e7720","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a set of standalone Python command-line scripts in `omp-plugin/scripts/` for budget-based run scheduling, canvas-packet validation, an append-only capture queue, catalogue drift checks, and CLI help-text linting.

## Interface

- `omp-plugin/scripts/budget_schedule.py` exports `decide`, `record_deferral`, `schedule`, `self_test`, and `main`; `main` is invoked as a script with `--request`, `--history` or `--coefficients`, `--deferrals`, or `--self-test`, and `schedule` calls `decide` and, for deferred decisions, `record_deferral`.
- `omp-plugin/scripts/canvas_packet.py` exports `validate_packet` (also bound as `normalize_packet` and `normalise_packet`), `find_dangling_refs`, `build_packet`, `skill_fields`, `check_duplicate_surface`, and `main`; `build_packet` calls `validate_packet` then `find_dangling_refs`, and `main` reads a packet from `--packet-file` or stdin, or runs `--check-duplicate-surface` or `--self-test`.
- `omp-plugin/scripts/capture_queue.py` exports `resolve_store`, `load_raw`, `fold`, `load_records`, `next_id`, `append_record`, `add_record`, `transition`, `promote_record`, `close_record`, and `list_records`; `main` exposes `add`, `list`, `promote`, and `close` subcommands, and `promote_record`/`close_record` call `transition`.
- `omp-plugin/scripts/catalog_lint.py` exports `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_table_py`, `parse_route_table_ts`, `twin_parity_diffs`, `registry_diffs`, `lint_repo`, `write_trio`, `run_main`, `self_test`, and `main`; `lint_repo` calls the parsers and `registry_diffs`, and `main` is run with `--repo` or `--self-test`.
- `omp-plugin/scripts/cli_agent_lint.py` exports `lint_text`, `lint_targets`, `parse_input_text`, and `main`; `main` accepts repeatable `--input` and `--help-file`, or stdin, and calls `parse_input_text` then `lint_targets`.

## Contracts

- In `budget_schedule.py`, `decide` returns `scheduled` when the unrounded forecast is `<​= budget`, otherwise `deferred` with a reason containing forecast, budget, and overage; `schedule` appends only deferred decisions when a deferrals path is given, adding `deferred_at`, and `main` returns `0` for either decision, `1` on self-test failure, and `2` when `--request` or both coefficient sources are missing.
- In `canvas_packet.py`, validation rejects non-object packets, unknown keys at packet/file/comment level, empty paths, duplicate paths with different summaries, and comment `line` values that are not a positive integer or `null`; it strips strings, POSIX-normalises paths, lowercases severity, sorts files by path and comments by file with null line last, and drops exact duplicate comments via a seen set. `build_packet` adds a `canvas/dangling-ref` finding for comment files absent from `files`; `main` returns `1` when findings are present, `2` on `OSError`/`ValueError`/`JSONDecodeError` with an error object on stderr.
- In `capture_queue.py`, `load_raw` raises `ValueError` for invalid JSON lines or records without a string `id`; `fold` keeps the last record per `id` and sorts by numeric suffix; `next_id` returns `S-` plus the maximum existing `S-<​number>` suffix plus one, zero-padded to four digits. `add_record` raises `ValueError` for empty text or a kind outside `KINDS`; `transition` raises `KeyError` for unknown ids and `ValueError` for non-`open` records before appending; `main` maps those to exit `2`.
- In `catalog_lint.py`, `lint_repo` returns `2` listing missing files, `1` with drift details when the catalog, SKILL, and route entry sets differ (after the named exclusions), when Python/TypeScript twin tables differ in entries, patterns, priority, or threshold, or when registry diffs exist, and `0` with three OK lines otherwise. `registry_diffs` returns early after schema errors from the loaded validator.
- In `cli_agent_lint.py`, `lint_text` produces warning findings for missing JSON, dry-run, examples, stdin, and idempotency mentions, and a blocker finding only for a non-negated interactive-default line; `main` returns `1` only when a blocker exists, `2` on input errors, and `0` otherwise.

## Connections

- `budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval`, calling `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`; otherwise it uses the standard library.
- `canvas_packet.py` reads the two fixed paths in `SURFACE_PATHS` under a repo root for `check_duplicate_surface` and reads packet JSON from a file or stdin; it writes only via `--out` when given.
- `capture_queue.py` defaults its store to `.gsd/capture-queue/seeds.jsonl` under `--repo`, uses a sibling `.lock` file with `fcntl.flock` when `fcntl` imports, and its self-test invokes itself and sibling scripts via `subprocess`.
- `catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and loads `tool_registry.py` from its own directory by path via `importlib`.
- `cli_agent_lint.py` only reads supplied help text; it does not execute the linted CLI in `lint_text`/`lint_targets`, while its self-test runs sibling scripts' `--help` via `subprocess`.

## Review notes

- Check `budget_schedule.py` changes against the comparison on the unrounded estimate versus the rounded `forecast_seconds` in output, the precedence of `--coefficients` over `--history`, and that scheduled decisions never reach `record_deferral`.
- Check `canvas_packet.py` changes for the sort key placing null lines last, the runtime-derived frontmatter/heading field sets in `skill_fields`, and the exit-code split between findings (`1`) and malformed input (`2`).
- Check `capture_queue.py` changes for append-only behaviour under `_store_lock`, the no-append guarantee on refused transitions, and `_fold_sort_key` handling of ids wider than four digits.
- Check `catalog_lint.py` changes for exclusion sets `NON_ENTRY_HEADINGS` and `ROUTE_EXCLUDED`, the string-aware TypeScript scanner, and that twin parity has no exclusions.
- Check `cli_agent_lint.py` changes for negation handling before interactive-pattern matching, merging of findings by id across targets, and sorted, de-duplicated `exit_codes` output.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/cli_agent_lint.py`
