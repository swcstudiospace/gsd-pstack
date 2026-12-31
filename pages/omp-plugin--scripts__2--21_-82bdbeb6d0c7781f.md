<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/21)","sourcesHash":"2309d1d13f88243c57dc5905da9839c853add4e4dcbfbfd39624ad489c40e22a","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py","omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/circuit_breaker.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone command-line tools and libraries for evidence checking, reference scanning, scheduling, packet validation, capture storage, catalogue consistency, circuit breaking, and CLI help linting.

## Interface

- `omp-plugin/scripts/bench_claim_check.py`: `main(argv)` with `--claims`, `--root`, `--self-test`; `load_claims(path)`, `parse_claims_json(raw)`, `parse_claims_text(text)`, and `check_claims(root, claims_path)` return sorted JSON-shaped results.
- `omp-plugin/scripts/blast_radius_scan.py`: `main(argv)` with `--root`, `--changed`, `--self-test`; `scan_tree(root, changed_entries)` and `read_changed(path)` produce the scan payload.
- `omp-plugin/scripts/budget_schedule.py`: `decide(request, coefficients)`, `record_deferral(path, decision)`, `schedule(request, coefficients, deferrals)`, `self_test()`, and `main(argv)` with `--request`, `--history`, `--coefficients`, `--deferrals`.
- `omp-plugin/scripts/canvas_packet.py`: `validate_packet(data)` with aliases `normalize_packet` and `normalise_packet`, `find_dangling_refs(packet)`, `build_packet(data)`, `skill_fields(text)`, `check_duplicate_surface(repo)`, and `main(argv)` with `--packet-file`, `--out`, `--repo`, `--check-duplicate-surface`.
- `omp-plugin/scripts/capture_queue.py`: `resolve_store(repo, file_arg)`, `load_raw(path)`, `fold(records)`, `load_records(path)`, `next_id(records)`, `add_record(...)`, `transition(...)`, `promote_record(...)`, `close_record(...)`, `list_records(...)`, and `main(argv)` with `add`, `list`, `promote`, and `close` subcommands.
- `omp-plugin/scripts/catalog_lint.py`: `parse_catalog(text)`, `parse_skill(text)`, `parse_route(text)`, `parse_route_table_py(text)`, `parse_route_table_ts(text)`, `twin_parity_diffs(py_table, ts_table)`, `registry_diffs(...)`, `lint_repo(root)`, and `main(argv)`.
- `omp-plugin/scripts/circuit_breaker.py`: exported `BreakerOpen`, `CircuitBreaker`, `fault_inject`, `self_test`, and `main`; `CircuitBreaker.call(fn, *args, **kwargs)` wraps a callable and `snapshot()` returns its state copy.
- `omp-plugin/scripts/cli_agent_lint.py`: `lint_text(text)`, `lint_targets(targets, exit_codes)`, `parse_input_text(raw, source)`, and `main(argv)` with `--input`, `--help-file`, `--json`, `--dry-run`, `--self-test`.

Calls visible in the source are through each file's `__main__` guard and internal functions; several `_self_test()` implementations invoke their own script via `subprocess`.

## Contracts

- `omp-plugin/scripts/bench_claim_check.py` marks a claim `unproven` when it has no evidence path, the resolved file is missing, or resolution escapes `--root`; exit codes are 0 when all claims are evidenced, 1 when any are unproven, and 2 for missing inputs, malformed JSON, or zero claims.
- `omp-plugin/scripts/blast_radius_scan.py` treats files with a NUL byte in the first 8192 bytes as graph nodes without extracted references, reports `changed_absent`, `dangling_ref`, `empty_changed`, and `unreadable_file` findings, and exits 1 when findings exist.
- `omp-plugin/scripts/budget_schedule.py` returns `scheduled` when forecast is less than or equal to budget and `deferred` otherwise; `schedule()` appends a timestamped deferral record only for a deferred decision when a deferrals path is supplied.
- `omp-plugin/scripts/canvas_packet.py` rejects unknown keys at packet, file, and comment levels, rejects the same normalized file path with different summaries, requires comment `line` to be a positive integer or null, lowercases severity, and adds `canvas/dangling-ref` when a comment file is absent from `files`.
- `omp-plugin/scripts/capture_queue.py` appends new record versions instead of rewriting lines, folds by last line per id, allocates `S-%04d` ids from the largest existing numeric suffix, and refuses unknown or already-closed ids in transitions before appending.
- `omp-plugin/scripts/catalog_lint.py` exits 2 when any guarded file is missing, 1 for trio drift, twin drift, or registry drift, and 0 only after all three checks pass.
- `omp-plugin/scripts/circuit_breaker.py` validates a non-empty name, integer `failure_threshold >= 1`, and finite `reset_seconds >= 0`; in half-open state it reserves one trial, and failure bookkeeping runs for `BaseException` exits.
- `omp-plugin/scripts/cli_agent_lint.py` emits one blocker rule, `cli/interactive-default`, and otherwise warning rules; exit 1 requires a blocker, exit 2 covers invalid input shapes and unreadable input files.

## Connections

All shown files use Python standard-library modules for argument parsing, JSON, paths, and temporary fixtures. `omp-plugin/scripts/budget_schedule.py` inserts its own directory into `sys.path` and calls `workbook_retrieval.forecast`, `workbook_retrieval.run_actual_seconds`, `workbook_retrieval.run_shape`, and `workbook_retrieval.fit_cost_model`. `omp-plugin/scripts/catalog_lint.py` loads `tool_registry.py` from its own directory by file location and reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`. `omp-plugin/scripts/capture_queue.py` optionally imports `fcntl` and uses a sibling `.lock` file for mutation locking when available. `omp-plugin/scripts/cli_agent_lint.py` lints supplied text; its self-test separately runs sibling scripts with `--help` via `subprocess`.

## Review notes

Check parser changes against both happy-path and malformed fixtures, especially evidence extraction order in `omp-plugin/scripts/bench_claim_check.py`, reference resolution and dangling-reference cases in `omp-plugin/scripts/blast_radius_scan.py`, and unknown-key handling in `omp-plugin/scripts/canvas_packet.py`. Preserve exit-code boundaries when changing validation. For `omp-plugin/scripts/capture_queue.py`, verify refusals leave the store byte-identical and folded output remains sorted by numeric id. For `omp-plugin/scripts/catalog_lint.py`, review trio exclusions separately from full twin parity, which includes lifecycle and fallback entries. For `omp-plugin/scripts/circuit_breaker.py`, test admission, trial reservation, stale completions, and interrupted trials through `CircuitBreaker.call`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/bench_claim_check.py`
- `omp-plugin/scripts/blast_radius_scan.py`
- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/circuit_breaker.py`
- `omp-plugin/scripts/cli_agent_lint.py`
