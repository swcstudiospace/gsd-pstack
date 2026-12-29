<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/17)","sourcesHash":"0e6c7e7c4c34dfb41baca1130b6d0dd029c91676ee08a1e57196ec92795a73e5","sourceSha":"a6814ac9f093634364b90ffaf95c81291b5cf926","sources":["omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/cli_agent_lint.py","omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py"]} -->
# omp-plugin/scripts (2/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a set of standalone Python command-line utilities for scheduling, packet validation, queue storage, linting, and filesystem inventory under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/budget_schedule.py` exports `decide`, `record_deferral`, `schedule`, `self_test`, and `main`; its CLI accepts `--request`, `--history`, `--coefficients`, `--deferrals`, and `--self-test`.
- `omp-plugin/scripts/canvas_packet.py` exports `validate_packet` (also `normalize_packet` and `normalise_packet`), `build_packet`, `find_dangling_refs`, `skill_fields`, `check_duplicate_surface`, and `main`; its CLI accepts `--repo`, `--packet-file`, `--out`, `--check-duplicate-surface`, and `--self-test`.
- `omp-plugin/scripts/capture_queue.py` exports `resolve_store`, `load_raw`, `fold`, `load_records`, `next_id`, `append_record`, `add_record`, `transition`, `promote_record`, `close_record`, `list_records`, and `main`; its CLI provides `add`, `list`, `promote`, and `close` subcommands.
- `omp-plugin/scripts/catalog_lint.py` exports parsers `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_table_py`, `parse_route_table_ts`, plus `twin_parity_diffs`, `registry_diffs`, `lint_repo`, and `main`.
- `omp-plugin/scripts/cli_agent_lint.py` exports `lint_text`, `lint_targets`, `parse_input_text`, and `main`; input comes from `--input`, `--help-file`, or stdin.
- `omp-plugin/scripts/code_quality.py` exports `Violation`, `check_python`, `check_web`, `scan`, and `main`; positional paths default to targets computed from the script location.
- `omp-plugin/scripts/codebase_inventory.py` exports `inventory` and `main`; its CLI requires `--root` unless `--self-test` is used.
- Each file runs as a script via `main()` guarded by `if __name__ == "__main__"`.

## Contracts

- `omp-plugin/scripts/budget_schedule.py`: `decide` returns `scheduled` when `workbook_retrieval.forecast` is `<​= budget_seconds`, otherwise `deferred` with a reason containing forecast, budget, and overage; `schedule` appends only deferred decisions when a deferrals path is given. Exit codes are 0 for a decision, 1 for self-test failure, 2 for missing `--request` or missing coefficient source.
- `omp-plugin/scripts/canvas_packet.py`: unknown keys at packet, file, and comment levels raise `ValueError`; paths are POSIX-normalised, strings stripped, files and comments sorted and de-duplicated, severity lower-cased, and the same path with different summaries rejected. Dangling comment refs add a `canvas/dangling-ref` finding, the packet is still emitted, and exit is 1; malformed input exits 2 with an error object on stderr and no packet on stdout; `findings` is emitted only when non-empty.
- `omp-plugin/scripts/capture_queue.py`: the JSONL store is append-only; status changes append a new version with the same `id` and readers fold by last line per `id`. Ids are `S-%04d` from the largest existing numeric suffix. Unknown or already-closed ids raise and append nothing; CLI exit is 2 for those cases. `add_record` rejects empty text and kinds outside `note|backlog|seed`.
- `omp-plugin/scripts/catalog_lint.py`: exit 0 requires equal entry sets across catalog, skill, and Python router, full Python/TypeScript router parity, and a valid registry; exit 1 is drift, exit 2 is a missing required file.
- `omp-plugin/scripts/cli_agent_lint.py`: only `cli/interactive-default` is a blocker; other rules are warnings. Exit 0 allows warnings, 1 requires a blocker, 2 is usage or input error.
- `omp-plugin/scripts/code_quality.py`: violations print as `path:lineno: rule: message`; exit 1 when violations exist, 2 on missing path or I/O error, and syntax errors are reported as `parse-error` violations.
- `omp-plugin/scripts/codebase_inventory.py`: output paths are repo-relative POSIX and sorted; `.git` directories are pruned, child directories containing a `.git` file are listed as submodules and not descended, symlinked directories are not followed. Exit 1 still emits the inventory when findings exist; exit 2 is for missing or invalid `--root`.

## Connections

- All shown modules use the Python standard library; `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and imports `workbook_retrieval` for `forecast`, `fit_cost_model`, `run_actual_seconds`, and `run_shape`.
- `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and loads `tool_registry.py` from its own directory at runtime.
- `omp-plugin/scripts/canvas_packet.py` reads the two paths in `SURFACE_PATHS` only for `--check-duplicate-surface`.
- `omp-plugin/scripts/capture_queue.py` uses `fcntl` flock on a `.lock` sidecar when available and accesses its JSONL store path resolved from `--repo` and `--file`.
- `omp-plugin/scripts/codebase_inventory.py` uses `os.scandir` and `stat` metadata only in the shown code.

## Review notes

- Check exit-code changes against every caller-visible branch, especially deferred versus scheduled, findings versus malformed input, and drift versus missing files.
- Check deterministic ordering after changes to sorting, de-duplication, folding, or JSON emission (`sort_keys`, indent, sorted lists).
- For `omp-plugin/scripts/capture_queue.py`, verify failed promote/close paths leave the store byte-identical and that new versions do not rewrite earlier lines.
- For `omp-plugin/scripts/catalog_lint.py`, verify exclusions apply only to the trio comparison, not to twin parity, and that registry references resolve to files and heading slugs.
- For `omp-plugin/scripts/code_quality.py`, verify allow markers suppress only the named rule on the same or previous line.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/cli_agent_lint.py`
- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
