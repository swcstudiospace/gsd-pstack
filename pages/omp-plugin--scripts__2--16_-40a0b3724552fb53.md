<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/16)","sourcesHash":"57d0012fed6d069f58d63fb8a79ec5cedec65e46de2c7e3c580afa8d4bd1294b","sourceSha":"d207e524466f8204d3759013e1c6db1a1b37d57d","sources":["omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/cli_agent_lint.py","omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py","omp-plugin/scripts/continual_learning.py","omp-plugin/scripts/core_contract.py"]} -->
# omp-plugin/scripts (2/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone command-line utilities and a shared contract helper for validating packets, maintaining a capture queue, linting catalogs and code, inventorying trees, and planning document edits in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/canvas_packet.py`: `validate_packet` (aliases `normalize_packet`, `normalise_packet`), `build_packet`, `find_dangling_refs`, `skill_fields`, and `check_duplicate_surface`; CLI reads a packet from stdin or `--packet-file`, writes to stdout or `--out`, and supports `--check-duplicate-surface` and `--self-test`.
- `omp-plugin/scripts/capture_queue.py`: `resolve_store`, `load_raw`, `fold`, `load_records`, `next_id`, `append_record`, `add_record`, `transition`, `promote_record`, `close_record`, and `list_records`; CLI subcommands are `add`, `list`, `promote`, and `close`.
- `omp-plugin/scripts/catalog_lint.py`: `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_table_py`, `parse_route_table_ts`, `twin_parity_diffs`, `registry_diffs`, and `lint_repo`; CLI takes `--repo` and `--self-test`.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text`, `lint_targets`, and `parse_input_text`; CLI accepts repeatable `--input` and `--help-file`, otherwise stdin.
- `omp-plugin/scripts/code_quality.py`: `Violation`, `check_python`, `check_web`, and `scan`; CLI takes optional paths and `--self-test`, defaulting to `core_app` and `omp-plugin/scripts` under the repository root derived from `__file__`.
- `omp-plugin/scripts/codebase_inventory.py`: `inventory`; CLI requires `--root` unless `--self-test` is given.
- `omp-plugin/scripts/continual_learning.py`: `plan_edits`, `apply_proposed_edits`, and `run_plan`; CLI takes `--input` (default stdin), `--agents-md`, and `--self-test`.
- `omp-plugin/scripts/core_contract.py`: `ContractError`, `validate_envelope`, `envelope`, `module_outcome`, `module_envelope`, `failure_class_for_outcome`, `route_for_failure`, `find_secrets`, `scan_paths`, `redact`, and `scrub`; CLI subcommands are `table`, `envelope`, and `scan`.

## Contracts

`omp-plugin/scripts/canvas_packet.py` accepts only kinds `pr-review` and `docs`, rejects unknown keys at every level, POSIX-normalises and strips paths, requires comment `line` to be a positive integer or null, lowercases `severity`, sorts and de-duplicates files and comments, and rejects the same path with different summaries. A comment referencing a missing file adds a `canvas/dangling-ref` finding and exit 1 while still emitting the packet; malformed input exits 2 with an error object on stderr.

`omp-plugin/scripts/capture_queue.py` appends one JSON object per line and folds by last version per `id`. New ids are `S-%04d` from the largest existing numeric suffix. `add_record` rejects empty text and kinds outside `note|backlog|seed`; transitions require an existing record whose current status is `open`, and `promote_record`/`close_record` reject empty values. Unknown or already-closed ids raise before appending.

`omp-plugin/scripts/catalog_lint.py` compares catalog, skill, and Python router entry sets after stated exclusions, then compares the full Python and TypeScript router tables including patterns, `PRIORITY`, and `CONFIDENCE_THRESHOLD`, then checks registry tools against router entries, catalog claims, playbook files, entry-point files, and anchors. Exit codes are 0 for sync, 1 for drift, and 2 for missing files.

`omp-plugin/scripts/cli_agent_lint.py` merges findings by id across targets; only `cli/interactive-default` has severity `blocker` and drives exit 1, other rules are warnings, and input errors exit 2.

`omp-plugin/scripts/code_quality.py` reports Python AST rules and web text rules as `path:lineno: rule: message`; a `code-quality: allow[...]` marker suppresses only the named rule on the same or preceding line, with Python markers taken from tokenized comments and web markers only from comment portions of a line. Parse errors become `parse-error` violations.

`omp-plugin/scripts/codebase_inventory.py` prunes `.git` directories, does not descend into submodule directories or symlinked directories, inventories symlinks to files under the link path, and emits findings from a closed code set; any finding gives exit 1 and a missing or invalid root gives exit 2.

`omp-plugin/scripts/continual_learning.py` checks each row in order as empty, unsourced, duplicate, then anchor-missing, and otherwise proposes `anchor_line` followed by `- {fact}`. Proposed facts are tracked so later identical rows in the same batch are duplicates.

`omp-plugin/scripts/core_contract.py` requires envelope `exit_code` 0 exactly for outcome `ok`, validates non-ok `error_class` against `OUTCOME_CLASS`, rejects reserved field overrides in `envelope`, and looks up outcomes only in `MODULE_EXITS`. `find_secrets` reports kind, offset, length, and a SHA-256 digest prefix; `redact` and `scrub` substitute matches iteratively and return `[redacted:unstable]` if masking does not stabilise within ten passes.

## Connections

All eight files import only the Python standard library in the code shown. `omp-plugin/scripts/catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and loads `tool_registry.py` from its own directory by path. `omp-plugin/scripts/canvas_packet.py` reads the two `SKILL.md` surfaces listed in `SURFACE_PATHS` for `--check-duplicate-surface`. `omp-plugin/scripts/capture_queue.py` uses a `.lock` sidecar file with `fcntl.flock` when `fcntl` is importable, and otherwise proceeds without locking. `omp-plugin/scripts/cli_agent_lint.py` self-test invokes sibling scripts via subprocess; the lint functions themselves operate on supplied text. `omp-plugin/scripts/codebase_inventory.py` reads only metadata via `os.scandir` and `stat` calls in the walk shown.

## Review notes

Check exit-code changes against each file's distinct 0/1/2 mapping, especially findings-versus-usage cases. Check sorting, de-duplication, and unknown-key rejection in `omp-plugin/scripts/canvas_packet.py` and `omp-plugin/scripts/capture_queue.py` before changing record or packet shapes. In `omp-plugin/scripts/catalog_lint.py`, verify the TypeScript scanner against escaped strings and nested brackets, and keep exclusions limited to the named sets. In `omp-plugin/scripts/code_quality.py`, verify markers inside strings do not suppress violations and markers for one rule do not suppress another. In `omp-plugin/scripts/codebase_inventory.py`, re-check symlink resolution against root, ancestor, broken, and escaping cases. In `omp-plugin/scripts/core_contract.py`, treat `MODULE_EXITS`, `OUTCOMES`, `ROUTES`, `FAILURE_CLASSES`, and `OUTCOME_CLASS` as coupled tables, and confirm new secret patterns do not place matched values in findings or scan output.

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
