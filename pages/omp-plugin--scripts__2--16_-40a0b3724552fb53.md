<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/16)","sourcesHash":"5355ac48485c562b111a3eb8d7b2dfd287caa1931671c8c20ab8f7adadef07be","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/cli_agent_lint.py","omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/core_contract.py"]} -->
# omp-plugin/scripts (2/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone command-line scripts in `omp-plugin/scripts` that validate structured packets, maintain an append-only capture queue, lint catalogues, help text and code, inventory a tree, plan document edits, and define a shared contract and secret-scan vocabulary.

## Interface

Each file is executed as a CLI via `main()` guarded by `if __name__ == "__main__"`, and most also expose importable functions.

- `omp-plugin/scripts/canvas_packet.py`: `validate_packet` (aliased as `normalize_packet` and `normalise_packet`), `find_dangling_refs`, `build_packet`, `skill_fields`, `check_duplicate_surface`, plus `--packet-file`, `--out`, `--check-duplicate-surface`, `--repo`, `--self-test`.
- `omp-plugin/scripts/capture_queue.py`: `resolve_store`, `load_raw`, `fold`, `load_records`, `next_id`, `append_record`, `add_record`, `transition`, `promote_record`, `close_record`, `list_records`, and `add`/`list`/`promote`/`close` subcommands.
- `omp-plugin/scripts/catalog_lint.py`: `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_table_py`, `parse_route_table_ts`, `twin_parity_diffs`, `parse_route_all`, `registry_diffs`, `lint_repo`, `--repo`, `--self-test`.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text`, `lint_targets`, `parse_input_text`, `--input`, `--help-file`, `--json`, `--dry-run`, `--self-test`; input comes from files or stdin.
- `omp-plugin/scripts/code_quality.py`: `Violation`, `check_python`, `check_web`, `scan`, positional paths, `--self-test`.
- `omp-plugin/scripts/codebase_inventory.py`: `inventory`, `CODES`, `--root`, `--self-test`.
- `omp-plugin/scripts/continual_learning.py`: `plan_edits`, `apply_proposed_edits`, `run_plan`, `--input`, `--agents-md`, `--self-test`.
- `omp-plugin/scripts/core_contract.py`: `ContractError`, `validate_envelope`, `envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, `scrub`, constants including `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, `OUTCOME_CLASS`, `MODULE_EXITS`, `SECRET_PATTERNS`, and `table`/`envelope`/`scan` subcommands.

No callers outside these files are shown, except self-tests that invoke their own script and, in `omp-plugin/scripts/cli_agent_lint.py`, sibling scripts' `--help` via `subprocess`.

## Contracts

- `omp-plugin/scripts/canvas_packet.py`: rejects non-object packets, unknown keys at every level, invalid `kind`, bad file/comment shapes, duplicate paths with differing summaries, and non-positive lines; `line` may be `null`. Its normalised output sorts and de-duplicates files/comments, lowercases `severity`, POSIX-normalises paths, strips strings, and emits deterministic JSON. Dangling comment refs add a `canvas/dangling-ref` finding and return 1 while still emitting the packet; malformed input returns 2 with an error object on stderr. `--check-duplicate-surface` returns 1 only when both named surfaces exist with the same frontmatter `name`.
- `omp-plugin/scripts/capture_queue.py`: rejects empty text, invalid `kind`, empty refs/values, unknown ids, and transitions from non-`open` records. Mutations append a new JSONL version under an `flock` when `fcntl` is available; readers fold last-version-per-id and sort numerically by id. Missing store reads as empty; CLI errors return 2.
- `omp-plugin/scripts/catalog_lint.py`: returns 2 when any of the five checked files is missing, 1 for trio mismatch, twin-table difference, or registry disagreement, otherwise 0. Registry validation is delegated to the sibling validator loaded at runtime.
- `omp-plugin/scripts/cli_agent_lint.py`: merges findings by id across targets, counts blockers/warnings, validates `exit_codes` as integers 0-255, returns 1 only when a blocker is present, and 2 on input errors.
- `omp-plugin/scripts/code_quality.py`: reports `Violation(path, lineno, rule, message)` records; a named allow marker on the same or preceding line suppresses only that rule. It returns 1 when violations exist and 2 for missing paths or I/O errors.
- `omp-plugin/scripts/codebase_inventory.py`: never opens file contents, prunes `.git` directories, does not descend into submodule or symlinked directories, emits sorted relative POSIX paths, returns 1 when findings exist and 2 for missing/invalid `--root`.
- `omp-plugin/scripts/continual_learning.py`: checks each row in order as `empty`, `unsourced`, `duplicate`, then `anchor-missing`; proposed edits preserve input order, and `apply_proposed_edits` raises `ValueError` when an anchor is absent. Planning returns 0 for well-formed input even when rows are skipped, and 2 for malformed input.
- `omp-plugin/scripts/core_contract.py`: `envelope` raises `ContractError` for reserved fields or rule violations, including the pairing of exit code 0 only with outcome `ok` and module-table mismatches. `find_secrets` returns kind, offset, length and digest prefix; `redact` and `scrub` replace pattern and canary matches through repeated passes and substitute a fixed withheld marker when masking does not stabilise within 10 passes or when a canary replacement still contains the canary.

## Connections

All shown code uses Python standard-library imports only. `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and dynamically loads `tool_registry.py` from its own directory. `omp-plugin/scripts/canvas_packet.py` reads the two `SKILL.md` paths in `SURFACE_PATHS` for its duplicate-surface check. `omp-plugin/scripts/capture_queue.py` defaults to `.gsd/capture-queue/seeds.jsonl` under `--repo` unless `--file` overrides it. `omp-plugin/scripts/code_quality.py` defaults to `core_app` and `omp-plugin/scripts` relative to the repository root derived from its own location. The remaining scripts take their inputs from argv, files, or stdin as listed above.

## Review notes

When changing any rule, exit code, finding id, sort key, or output field, update and run that file's `--self-test`, because several fixtures assert exact ids, counts, ordering, and exit codes. Changes to `omp-plugin/scripts/core_contract.py` require checking every `MODULE_EXITS` row against `validate_envelope` pairing rules. Changes to parsing in `omp-plugin/scripts/catalog_lint.py` require checking both the trio sets and the full Python/TypeScript table parity, since the twin check has no exclusions. Changes to filesystem walking in `omp-plugin/scripts/codebase_inventory.py` or queue mutation in `omp-plugin/scripts/capture_queue.py` should be checked against the self-test cases covering symlinks, submodules, closed/unknown ids, and unchanged bytes after refused operations.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/cli_agent_lint.py`
- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
- `omp-plugin/scripts/continual_learning.py`
- `omp-plugin/scripts/core_contract.py`
