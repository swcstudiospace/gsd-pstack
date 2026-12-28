<!-- openwiki:v1 {"module":"omp-plugin/scripts (8/17)","sourcesHash":"82189c84526416007ecaa92b12bb344b1fbb6e4dfec6284b2d4dcac411298c40","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py","omp-plugin/scripts/plan_import_check.py"]} -->
# omp-plugin/scripts (8/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone Python checks and kernels under `omp-plugin/scripts` for merge state, milestone and phase readiness, plugin admission, validation evidence, adapter contracts, phase-loop dispatch, and imported-plan conflicts.

## Interface

- `omp-plugin/scripts/merge_conflict_scan.py`: CLI with `--root`, `--porcelain-file`, `--self-test`; exports `parse_porcelain`, `scan_markers`, `live_porcelain`, `build_result`, `main`. Prints sorted JSON `{conflict_markers, counts, unmerged}`.
- `omp-plugin/scripts/milestone_close_check.py`: CLI requiring `--root`; exports `parse_roadmap_phases`, `check_milestone`, `main`. Prints `{blockers, phases, ready}`.
- `omp-plugin/scripts/new_plugin_pr_check.py`: CLI taking a fixture positionally, via `--fixture-file`, `--fixture-json`, or stdin `-`, plus optional `--root`; exports `validate_fixture`, `check_pr`, `main`. Prints `{qualifies, reasons}`.
- `omp-plugin/scripts/nyquist_gap_audit.py`: CLI with `--phase-dir`; exports `extract_requirement_ids`, `audit_phase`, `main`. Prints `{checks, gaps, phase}`.
- `omp-plugin/scripts/orchestrate_plan_check.py`: CLI requiring `--root`; exports `check_orchestrate_tree`, `main`. Prints `{adapters, findings}`.
- `omp-plugin/scripts/phase_graph.py`: library `PhaseGraph`, `Node`, `read_jsonl`, `append_jsonl`, `GraphError`, `Refused`; CLI only exposes `show` and `--self-test`.
- `omp-plugin/scripts/phase_loop.py`: CLI subcommands `points`, `dispatch`, `dispatch-phase`, `classify`; exports `dispatch_point`, `dispatch_phase`, `step_report`, `classify_worker_failure`, `route_worker_failure`, `run_with_retry`.
- `omp-plugin/scripts/plan_import_check.py`: CLI with `--plan` and `--root`; exports `extract_entries`, `parse_plan_json`, `load_plan`, `load_decisions`, `check_plan`, `main`. Prints `{accepted, conflicts}`.

Callers shown are the CLIs themselves and their `_self_test` functions, which invoke the CLI via `subprocess`.

## Contracts

Most checkers emit deterministic sorted JSON and use exit `0` for pass, `1` for findings, `2` for usage or malformed input; `phase_loop.py` additionally maps `3`–`6` to skill, workbook, verification, and chain failures. `merge_conflict_scan.py` treats porcelain XY pairs in `UNMERGED_XY` or containing `U` as unmerged, and flags lines matching exactly seven leading `<​` at column 0, skipping `.git`, symlinks, and files containing NUL. Its live leg converts missing git, non-zero git exit, or timeout into `LiveLegUnavailable` and exit `2`. `milestone_close_check.py` requires a readable `ROADMAP.md` naming at least one phase; a phase is `complete` only when a direct child file is `SUMMARY.md` or ends `-SUMMARY.md`, case-insensitive. `new_plugin_pr_check.py` rejects invalid names, non-`third_party/<​name>` sources, paths escaping the plugin folder, blocked folders or manifest keys, disallowed file types, missing `.cursor-plugin/plugin.json`, outside `logo`/`mcpServers` paths, unadded `mcpServers` file references, and inline MCP servers with `command` or without an `https:​//` URL. `nyquist_gap_audit.py` extracts requirement IDs only from `PLAN.md`/`REQUIREMENTS.md` sources and classifies each as `covered`, `unproven`, or `gap` based on word-boundary mentions in validation/verification versus summary/UAT files. `orchestrate_plan_check.py` accepts `contract.json` only with non-empty `stdin`/`stdout` strings and unique integers in `0..255`, otherwise derives advertisement from source regexes and emits finding codes from `CODES`. `phase_graph.py` folds an append-only JSONL log, validates `seq`, `from`, and transition legality per node, ignores an unterminated tail in `read_jsonl`, requires non-empty evidence for `LAND`, records hold origin for `RESUME`, and raises `Refused` without appending on illegal events or stale `expect_seq`. `phase_loop.py` returns `no_manifest` with exit `0` when no manifest exists, `not_attached` with exit `0` for unattached points, never retries non-transient failures in `run_with_retry`, and bounds transient retries by `core_contract` `max_attempts` and `BACKOFF_SECONDS`. `plan_import_check.py` normalizes IDs to uppercase, compares text after stripping the ID, emphasis, case, whitespace runs, and edge punctuation, reports duplicate-in-plan and decision mismatches as conflicts, and lets the first decision source win.

## Connections

All shown files use only the standard library. `merge_conflict_scan.py` runs `git -C <​root> status --porcelain -z` with `GIT_TERMINAL_PROMPT=0`, `LC_ALL=C`, and a 30-second timeout. `phase_graph.py` inserts its own directory into `sys.path` and depends on sibling `fsio.locked`; its log lives at `<​root>/.gsd/_graph/<​graph>.jsonl` with a `.lock` sidecar. `phase_loop.py` lazily loads sibling `core_contract.py` and `skill_chains.py` by file location and optionally receives a `phase_graph.PhaseGraph` instance for recorded retry attempts. The other checkers read only the filesystem trees, fixtures, or stdin named by their arguments, except in `--self-test`, which writes under `tempfile.TemporaryDirectory`.

## Review notes

Check that exit-code changes preserve the stdout/stderr split: most exit-`2` paths write JSON errors to stderr with empty stdout, while `phase_graph.py` `show` prints its usage-error JSON to stdout and `phase_loop.py` prints usage errors via its JSON printer. Verify sorted output, deduplication, and path rendering for non-UTF-8 names in `merge_conflict_scan.py`. For `milestone_close_check.py` and `nyquist_gap_audit.py`, test case-insensitive suffix handling and direct-child versus nested files. For `new_plugin_pr_check.py`, test rename/copy handling is absent, `./` stripping, `third_party/` prefix handling, and case-insensitive existing-folder detection. For `orchestrate_plan_check.py`, test adapters-dir search order and excluded test/support directories. For `phase_graph.py`, test interrupted-tail truncation under lock, `hold_origin` restoration, `attempts()` reset on `REPROPOSE`, and composite `land`/`begin_attempt` sequences. For `phase_loop.py` and `plan_import_check.py`, test severity ordering, manifest-null versus absent handling, first-source-wins ordering, and that conflicted IDs are removed from `accepted`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
- `omp-plugin/scripts/plan_import_check.py`
