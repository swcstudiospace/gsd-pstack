<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/18)","sourcesHash":"aaa70636308e1006a0cd345bff55d182e0076fbe3bccade64d331378df4e7720","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides standalone Python CLI scripts in `omp-plugin/scripts/` for budget-based scheduling, canvas-packet validation, append-only capture storage, and consistency and CLI-help linting.

## Interface

- `omp-plugin/scripts/budget_schedule.py`: exports `decide`, `record_deferral`, `schedule`, `self_test`, and `main`. Its CLI accepts `--request`, `--history`, `--coefficients`, `--deferrals`, and `--self-test`, and prints the decision as JSON.
- `omp-plugin/scripts/canvas_packet.py`: exports `validate_packet` (also bound as `normalize_packet` and `normalise_packet`), `find_dangling_refs`, `build_packet`, `skill_fields`, `check_duplicate_surface`, and `main`. Its CLI reads a packet from `--packet-file` or stdin, can write with `--out`, and accepts `--check-duplicate-surface`, `--repo`, and `--self-test`.
- `omp-plugin/scripts/capture_queue.py`: exports `resolve_store`, `load_raw`, `fold`, `load_records`, `next_id`, `append_record`, `add_record`, `transition`, `promote_record`, `close_record`, `list_records`, and `main`. Its CLI provides `add`, `list`, `promote`, and `close` subcommands, plus `--repo`, `--file`, `--json`, and `--self-test`.
- `omp-plugin/scripts/catalog_lint.py`: exports `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_all`, `parse_route_table_py`, `parse_route_table_ts`, `twin_parity_diffs`, `registry_diffs`, `lint_repo`, `write_trio`, `run_main`, `self_test`, and `main`. Its CLI accepts `--repo` and `--self-test`.
- `omp-plugin/scripts/cli_agent_lint.py`: exports `lint_text`, `lint_targets`, `parse_input_text`, and `main`. Its CLI accepts repeatable `--input` and `--help-file`, plus `--json`, `--dry-run`, and `--self-test`, and can also read stdin.

## Contracts

- `omp-plugin/scripts/budget_schedule.py`: `decide` returns `scheduled` when the forecast is `<​=` the budget and `deferred` otherwise, always including `run`, rounded `forecast_seconds`, `budget_seconds`, `decision`, and `reason`. `schedule` appends the decision with `deferred_at` only when the decision is deferred and a deferral path is supplied. `main` returns 0 after printing a decision, 2 when `--request` is missing or neither `--coefficients` nor `--history` is supplied.
- `omp-plugin/scripts/canvas_packet.py`: `validate_packet` rejects non-object packets, unknown keys at packet, file, and comment levels, invalid `kind`, duplicate paths with different summaries, and comment `line` values that are not positive integers or null. It strips strings, POSIX-normalises paths, lowercases severity, sorts files by path and comments by `(file, line, severity, body)` with null lines last within a file, and removes exact duplicate files and comments. `build_packet` adds a `canvas/dangling-ref` finding when a comment names no packet file. `main` returns 1 when findings are present, 2 for `OSError`, `ValueError`, or JSON decode errors with an error object on stderr, and 0 otherwise; `--check-duplicate-surface` returns 1 when a finding is emitted.
- `omp-plugin/scripts/capture_queue.py`: records are appended as one JSON object per line and never rewritten by the shown operations; readers fold by keeping the last record for each `id`, sorted with `_fold_sort_key`. New ids are `S-` plus the next number after the largest existing `S-<​number>` id, zero-padded to four digits. `add_record` rejects empty text and kinds outside `note`, `backlog`, and `seed`. `transition` raises `KeyError` for unknown ids and `ValueError` for records whose current status is not `open`; `main` maps those failures to exit 2. `list_records` filters by status and kind when supplied.
- `omp-plugin/scripts/catalog_lint.py`: `lint_repo` returns 2 listing every missing required file, 1 for trio drift, router-twin parse errors or drift, or registry drift, and 0 only after trio, twin, and registry checks all pass. The trio comparison excludes the listed non-entry headings and route entries `lifecycle` and `fallback`. Twin parity compares entries in order, `shape`, `workbook`, `done_check`, decoded patterns and weights, `PRIORITY`, and `CONFIDENCE_THRESHOLD`. Registry checks stop after schema errors; otherwise they check router membership, playbook and entry-point file existence, catalog anchors, and coverage of every coupled catalog entry.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text` reports warnings for absent JSON, dry-run, examples, stdin, and idempotency mentions, and a blocker only for a non-negated line matching an interactive-default pattern. Findings are sorted by id, merged by id across targets with target names sorted and deduplicated in the summary, and counted in `lint_targets`. `main` returns 1 when any blocker is present, 2 for input or usage errors with JSON on stderr, and 0 otherwise.

## Connections

- `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval`, calling `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- `omp-plugin/scripts/canvas_packet.py` reads the two paths in `SURFACE_PATHS` under the supplied repo for `check_duplicate_surface`, deriving fields from frontmatter keys and heading slugs at runtime.
- `omp-plugin/scripts/capture_queue.py` uses a sidecar `.lock` file with `fcntl.flock` when `fcntl` is importable, and otherwise proceeds without locking.
- `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json` under the repo root, and loads `tool_registry.py` from its own directory by file path.
- `omp-plugin/scripts/cli_agent_lint.py` reads captured help text only in `main`; it invokes subprocesses only inside its self-test.

## Review notes

- Check changes to forecast input shape, budget comparison, rounding, or deferral writing in `omp-plugin/scripts/budget_schedule.py` against both scheduled and deferred outcomes, including the no-deferral-path case.
- Check changes to key sets, sorting, deduplication, path normalisation, or finding construction in `omp-plugin/scripts/canvas_packet.py` for round-trip behaviour and for exit 1 versus exit 2 cases.
- Check changes to id allocation, folding, filtering, locking, or append behaviour in `omp-plugin/scripts/capture_queue.py` for unknown-id, already-closed, and concurrent-append cases, including preservation of earlier lines.
- Check changes to parsers or exclusions in `omp-plugin/scripts/catalog_lint.py` against trio drift, twin drift, registry drift, missing-file exit 2, and parse-error handling.
- Check changes to patterns, negations, input parsing, or exit-code validation in `omp-plugin/scripts/cli_agent_lint.py` for blocker versus warning classification and for merged-target summaries.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/cli_agent_lint.py`
