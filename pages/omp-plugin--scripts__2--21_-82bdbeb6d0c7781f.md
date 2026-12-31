<!-- openwiki:v1 {"module":"omp-plugin/scripts (2/21)","sourcesHash":"19d299ac60db5129f50bf307dc52971cfa706e11f4dc96f86763819487a943f8","sourceSha":"f83314e0e58c62ecd4ee11d0a1f2469ccbd3da96","sources":["omp-plugin/scripts/bench_claim_check.py","omp-plugin/scripts/blast_radius_scan.py","omp-plugin/scripts/budget_schedule.py","omp-plugin/scripts/canvas_packet.py","omp-plugin/scripts/capture_queue.py","omp-plugin/scripts/catalog_lint.py","omp-plugin/scripts/chaos_drills.py","omp-plugin/scripts/circuit_breaker.py","omp-plugin/scripts/cli_agent_lint.py"]} -->
# omp-plugin/scripts (2/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase is a set of standalone, mostly read-only Python CLI scripts in `omp-plugin/scripts/` that check, schedule, queue, and lint repository artefacts without a shared framework.

## Interface

Each file is executable via `main(argv)` guarded by `if __name__ == "__main__"`, with `--self-test` in most. `omp-plugin/scripts/bench_claim_check.py` exports `load_claims`, `parse_claims_text`, `parse_claims_json`, and `check_claims(root, claims_path)`. `omp-plugin/scripts/blast_radius_scan.py` exports `scan_tree(root, changed_entries)` and `read_changed`. `omp-plugin/scripts/budget_schedule.py` exports `decide`, `schedule`, and `record_deferral`. `omp-plugin/scripts/canvas_packet.py` exports `validate_packet` (aliased as `normalize_packet`/`normalise_packet`), `build_packet`, `find_dangling_refs`, `skill_fields`, and `check_duplicate_surface`. `omp-plugin/scripts/capture_queue.py` exports `add_record`, `promote_record`, `close_record`, `list_records`, `load_records`, `fold`, and `next_id`, driven by `add`/`list`/`promote`/`close` subcommands. `omp-plugin/scripts/catalog_lint.py` exports `lint_repo`, `parse_catalog`, `parse_skill`, `parse_route`, `parse_route_table_py`, `parse_route_table_ts`, `twin_parity_diffs`, and `registry_diffs`. `omp-plugin/scripts/chaos_drills.py` exports `run_drills` and `drills_ok`. `omp-plugin/scripts/circuit_breaker.py` exports `CircuitBreaker` (with `call` and `snapshot`), `BreakerOpen`, and `fault_inject`. `omp-plugin/scripts/cli_agent_lint.py` exports `lint_text`, `lint_targets`, and `parse_input_text`. Self-tests invoke the same functions directly and re-invoke the script via `subprocess`.

## Contracts

Exit codes follow a shared pattern: 0 success/no blocking findings, 1 findings or test failure, 2 usage or malformed input, with errors as JSON on stderr where implemented. Output JSON is sorted and deterministic in `bench_claim_check.py`, `blast_radius_scan.py`, `canvas_packet.py`, and `cli_agent_lint.py`. In `bench_claim_check.py`, a claim is `evidenced` only if its extracted evidence path resolves inside `--root` and `is_file()`; missing, absent, or escaping paths are `unproven`. In `blast_radius_scan.py`, files with a NUL byte in the first 8192 bytes get no reference extraction, unreadable UTF-8 yields `unreadable_file`, and `affected` is ordered by `(depth, path)` from BFS over reverse references. `canvas_packet.py` rejects unknown keys at every level, rejects duplicate paths with differing summaries, requires comment `line` to be a positive int or null, and adds `findings` only when non-empty. `capture_queue.py` never rewrites lines: status changes append a new version and `fold` keeps the last per `id`; unknown or already-closed ids raise and append nothing. `circuit_breaker.py` validates `failure_threshold >= 1` and finite `reset_seconds >= 0`, admits exactly one half-open trial, and runs failure/success bookkeeping even on `BaseException`. `budget_schedule.py` returns `scheduled` when `forecast <​= budget`, else `deferred` with forecast, budget, and overage in `reason`. `catalog_lint.py` returns 2 when any of its five source files is missing. `cli_agent_lint.py` treats only `cli/interactive-default` as a blocker; other rules are warnings.

## Connections

All shown scripts use only the standard library except for sibling imports. `budget_schedule.py` inserts its own directory into `sys.path` and calls `workbook_retrieval.forecast`, `fit_cost_model`, `run_shape`, and `run_actual_seconds`. `chaos_drills.py` imports `circuit_breaker`, `disaster_recovery`, `fair_queue`, `run_record`, `run_replay`, `verdict_gate`, and `workbook_versions` from the same directory. `catalog_lint.py` reads `omp-plugin/docs/command-suite.md`, `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/suite_route.ts`, and `omp-plugin/registry/tools.json`, and dynamically loads `tool_registry.py` from its own directory. `canvas_packet.py` reads the two `SURFACE_PATHS` SKILL.md files only under `--check-duplicate-surface`. `capture_queue.py` persists to `.gsd/capture-queue/seeds.jsonl` by default and uses `fcntl.flock` on a `.lock` sidecar when available. `cli_agent_lint.py` never executes the target CLI; it only reads `--input`, `--help-file`, or stdin.

## Review notes

Check path containment and normalisation changes in `bench_claim_check.py` (`_evidenced`) and `blast_radius_scan.py` (`_resolve_relative`, `_norm_entry`), since both decide trust boundaries. Check extraction-order changes in `bench_claim_check.py` and heading/table parsing in `catalog_lint.py` and `canvas_packet.py`, where a regex change silently alters the entry set. In `capture_queue.py`, verify any change preserves append-only writes, lock scope, and byte-identical refusal. In `circuit_breaker.py`, verify trial reservation, stale-completion handling, and lock boundaries. In `chaos_drills.py` and `budget_schedule.py`, verify injected clocks/fixtures remain the only time sources affecting determinism claims in output.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/bench_claim_check.py`
- `omp-plugin/scripts/blast_radius_scan.py`
- `omp-plugin/scripts/budget_schedule.py`
- `omp-plugin/scripts/canvas_packet.py`
- `omp-plugin/scripts/capture_queue.py`
- `omp-plugin/scripts/catalog_lint.py`
- `omp-plugin/scripts/chaos_drills.py`
- `omp-plugin/scripts/circuit_breaker.py`
- `omp-plugin/scripts/cli_agent_lint.py`
