<!-- openwiki:v1 {"module":"omp-plugin/scripts (10/19)","sourcesHash":"a4c9adc017f4718a218ab8fdf02408d943463315d07ae10844520b8e05359f82","sourceSha":"86dbff615b36c6489c6da997a056999f7d01cd0e","sources":["omp-plugin/scripts/memory_fabric.py","omp-plugin/scripts/merge_conflict_scan.py","omp-plugin/scripts/milestone_close_check.py","omp-plugin/scripts/new_plugin_pr_check.py","omp-plugin/scripts/nyquist_gap_audit.py","omp-plugin/scripts/orchestrate_plan_check.py","omp-plugin/scripts/phase_graph.py","omp-plugin/scripts/phase_loop.py"]} -->
# omp-plugin/scripts (10/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module is a set of standalone Python scripts under `omp-plugin/scripts/` providing shared memory, phase-state, dispatch, and read-only audit checks for pool, phase, and plugin workflows.

## Interface (exported names and what calls them)

All scripts expose `main()` and `--self-test`, run as CLIs, and print sorted JSON except where noted. `omp-plugin/scripts/memory_fabric.py` exports `publish`, `query`, `brief`, `sync_events`, `export_capsule`, `pending`, `ack`, `ingest`, `read_entries`, `clean_text`, `log_path`, and `FabricError`; its subcommands are `publish`, `query`, `brief`, `sync-events`, `export`, `pending`, `ack`, and `ingest`, with `brief` returning markdown. `omp-plugin/scripts/phase_graph.py` exports `PhaseGraph`, `Node`, `read_jsonl`, `append_jsonl`, `GraphError`, and `Refused`, with CLI `show`. `omp-plugin/scripts/phase_loop.py` exports `dispatch_point`, `dispatch_phase`, `step_report`, `classify_worker_failure`, `route_worker_failure`, `run_with_retry`, and `PhaseLoopError`, with CLI `points`, `dispatch`, `dispatch-phase`, and `classify`. The read-only checkers export one core function each: `parse_porcelain`, `scan_markers`, `live_porcelain`, `build_result` in `omp-plugin/scripts/merge_conflict_scan.py`; `parse_roadmap_phases` and `check_milestone` in `omp-plugin/scripts/milestone_close_check.py`; `validate_fixture` and `check_pr` in `omp-plugin/scripts/new_plugin_pr_check.py`; `extract_requirement_ids` and `audit_phase` in `omp-plugin/scripts/nyquist_gap_audit.py`; and `check_orchestrate_tree` in `omp-plugin/scripts/orchestrate_plan_check.py`. Within the given source, cross-calls are: `phase_loop` dynamically loads siblings and optionally calls `PhaseGraph` methods in `run_with_retry`; `memory_fabric` calls its own public functions from `sync_events` and `ingest`.

## Contracts (invariants and failure behaviour the code enforces)

`memory_fabric.py` validates scope, kind, origin, status, names, repo-relative paths, worker range, and size limits (`MAX_TEXT`, `MAX_DATA`, `MAX_ENTRIES`, `MAX_BYTES`); `publish` holds an exclusive `flock`, truncates an unterminated tail, rejects hard-linked or oversize logs, assigns `seq` as max plus one, deduplicates by `digest`, and fsyncs. `ingest` accepts only `learning`/`evidence` with `external_id`. `ack` rejects moving backwards or past the last `seq`. `brief` caps non-core entries via `UNTRUSTED_MAX` and gives them no tool/workbook/unit relevance in `_score`. `phase_graph.py` permits only the `TRANSITIONS` table, requires non-empty evidence for `LAND`, returns `RESUME` to the recorded hold origin, checks `seq`/`from`/`to` continuity in `fold`, raises `Refused` without appending on illegal events or stale `expect_seq`, and ignores an unterminated tail in `read_jsonl`. `phase_loop.py` returns `no_manifest`/`not_attached` with exit 0, maps failures through `_SEVERITY_RANK` with verification highest, and retries only route `retry` failures up to `max_attempts` with `BACKOFF_SECONDS`. The checkers use exit 0/1/2 conventions detailed in their code: findings or gaps give 1, usage/malformed/unavailable input gives 2 with JSON on stderr and empty stdout where implemented. `merge_conflict_scan.py` raises `ValueError` on malformed porcelain lines and `LiveLegUnavailable` when git is missing, fails, or times out. `milestone_close_check.py` raises `ValueError` for missing/unreadable or phase-less `ROADMAP.md`. `new_plugin_pr_check.py` accumulates reasons for name/source mismatch, blocked folders/keys, disallowed files, outside paths, and inline MCP `command` or non-`https:​//` URLs. `nyquist_gap_audit.py` classifies ids as `covered`, `unproven`, or `gap` only. `orchestrate_plan_check.py` emits findings for missing/malformed contracts and missing stdin/stdout/exit-code advertisement.

## Connections (what it depends on)

All files use the Python standard library. `memory_fabric.py` imports sibling `fsio` and lazily loads `dispatch_events` for text cleaning and event-log reading; it reads/writes `.gsd/_fabric/<​scope>.jsonl`, `.ack.json`, and `.gsd/memory/fabric-<​scope>.md`. `phase_graph.py` imports `fsio` for locking and uses `<​root>/.gsd/_graph/<​graph>.jsonl` plus a `.lock` sidecar. `phase_loop.py` lazily loads `core_contract.py` and `skill_chains.py`, calling `load`, `validate`, `chosen_entries`, `run_chain`, `module_outcome`, and `route_for_failure`. `merge_conflict_scan.py` optionally runs `git status --porcelain -z` via `subprocess`. The other checkers only read caller-supplied trees: `.planning/` in `milestone_close_check.py`, a phase directory in `nyquist_gap_audit.py`, `third_party/` in `new_plugin_pr_check.py`, and the searched `adapters` locations in `orchestrate_plan_check.py`.

## Review notes (what to check when it changes)

Check any change to validation regexes, limits, or `_digest` fields against deduplication and rejection behaviour; to `_score`, `UNTRUSTED_MAX`, or `_quote` against brief ordering and non-core rendering; to `publish` locking, tail-truncation, `st_nlink`, or byte accounting against concurrent appends; to `TRANSITIONS`, `_target`, or `Node.attempts` against hold/resume and retry counting; to `_SEVERITY_RANK` or exit-code mapping against dispatch short-circuiting in `dispatch_phase`; and to each checker's parsing regexes, allowlists, suffix tables, sorting, and 0/1/2 exits, since outputs are consumed as deterministic JSON.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/memory_fabric.py`
- `omp-plugin/scripts/merge_conflict_scan.py`
- `omp-plugin/scripts/milestone_close_check.py`
- `omp-plugin/scripts/new_plugin_pr_check.py`
- `omp-plugin/scripts/nyquist_gap_audit.py`
- `omp-plugin/scripts/orchestrate_plan_check.py`
- `omp-plugin/scripts/phase_graph.py`
- `omp-plugin/scripts/phase_loop.py`
