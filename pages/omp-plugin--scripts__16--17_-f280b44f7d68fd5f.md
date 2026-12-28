<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/17)","sourcesHash":"67cd80b91e66902ef7ea455718f3c0323aa41af6655d7a8ff73211b445161637","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/thermo_slots.py","omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py"]} -->
# omp-plugin/scripts (16/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts in `omp-plugin/scripts/` for planning reviews, validating registries and records, scanning documentation trees, capturing UI evidence, and gating run completion, mostly as deterministic JSON-producing command-line tools.

## Interface (exported names and what calls them)

- `omp-plugin/scripts/thermo_slots.py`: `validate_request`, `build_slot_plan`, and `main`; `main` is the CLI entry and calls `build_slot_plan`, which calls `validate_request`. It accepts either `--input-file` or `--branch-ref`/`--scope-path`, plus `--repo`, `--out`, and `--self-test`.
- `omp-plugin/scripts/thread_store.py`: `parse_frontmatter`, `scan_threads`, and `main`; `main` resolves the root, calls `scan_threads`, and prints its result. CLI forms include a positional path, `--root`, or `--repo`, plus `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/tool_registry.py`: `TOOL_SCHEMA`, `REGISTRY_SCHEMA`, `validate_registry`, `load_registry`, `default_registry_path`, `tools_by_name`, `tool_by_suite_entry`, `self_test`, and `main`; `main` calls `load_registry` and optionally `tools_by_name`.
- `omp-plugin/scripts/uat_test_plan.py`: `Criterion`, `find_evidence_path`, `parse_criteria`, `classify`, `derive_phase`, `build_plan`, and `main`; `main` reads one markdown file and calls `build_plan`, which calls `parse_criteria`, `classify`, and `derive_phase` unless `--phase` is given.
- `omp-plugin/scripts/ui_capture.py`: `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, `build_review_record`, and `main`; `main` parses surfaces and calls `capture_surfaces`. It accepts `--repo`, `--tool`, `--run-id`, repeated `--surface`, `--force-absent`, `--self-test`, or one positional target.
- `omp-plugin/scripts/validate-plugins.sh`: Bash CLI taking an optional repo-root argument; it reads `omp-plugin/required-plugins.txt` under that root and prints `PASS`, `FAIL`, or `SKIP` lines.
- `omp-plugin/scripts/verdict_gate.py`: `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, `load_registry_entry`, and `main`; the CLI `check` subcommand calls `load_registry_entry` and `assert_completable`.
- `omp-plugin/scripts/verification_map_check.py`: `has_trigger`, `has_evidence_rule`, `has_done_check`, `check_skills_tree`, and `main`; `main` requires `--root` unless `--self-test` is used and prints the result of `check_skills_tree`.
- `omp-plugin/scripts/work_digest.py`: `parse_events`, `build_digest`, and `main`; `main` calls `parse_events` for `--events-file` input or the internal git-log path otherwise, then `build_digest`.
- `omp-plugin/scripts/workbook_retrieval.py`: `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, `load_run_records`, `self_test`, and `main`; `main` calls `retrieve` for `--brief` or `forecast_report(load_run_records(...))` for `--forecast-report`.

## Contracts (invariants and failure behaviour the code enforces)

- `omp-plugin/scripts/thermo_slots.py` rejects unknown request keys, requires non-empty `branch_ref` and a list of non-empty `scope_paths`, de-duplicates and sorts resolved scope paths, and returns exactly three slots in the fixed `RUBRIC_SLOTS` order for a valid scope. Missing, escaping, directory, absent, or empty scope returns empty `slots`, `verdict_tsv_ref: null`, one `thermo/scope-missing` finding, and exit 1 from `main`; malformed input returns exit 2 with an error object on stderr.
- `omp-plugin/scripts/thread_store.py` emits only records with no findings in `threads`, sorted by slug; `counts.open` includes `open` and `in_progress`. Invalid records produce sorted findings and exit 1; missing root or threads directory produces exit 2 and no stdout packet.
- `omp-plugin/scripts/tool_registry.py` validates registry structure and cross-record rules including duplicate tool names, duplicate `suite_entry`, duplicate cue patterns, cue-family membership and weights, `state_dir == ".gsd/<​name>"`, non-empty verification legs, and `ww_task`/coverage consistency. `load_registry` raises `ValueError` for unreadable, non-JSON, or invalid registries; `main` returns 1 on validation or lookup failure.
- `omp-plugin/scripts/uat_test_plan.py` assigns sequential `TC-001` identifiers in document order, including gaps. Empty criteria and unmapped non-checklist criteria become `gap` cases; `main` returns 0 when a plan is emitted and 1 when the input path is not a file.
- `omp-plugin/scripts/ui_capture.py` returns exit 0 only when every surface is `CAPTURED`, exit 2 for `INCONCLUSIVE`, and exit 1 for usage errors. `_require_segment` rejects tool, run-id, and surface names containing `..` or characters outside its pattern. `normalise_pillar` drops non-integer or out-of-range grades and grades without a capture pointer to `grade: None` with status `INCONCLUSIVE`.
- `omp-plugin/scripts/validate-plugins.sh` runs with `set -euo pipefail`, exits 1 when `required-plugins.txt` is missing or empty, and exits 1 at the end if any check set `FAILED`. Uninitialized-submodule cases are skipped only when `ALLOW_UNINITIALIZED_SUBMODULES=1`; otherwise they fail.
- `omp-plugin/scripts/verdict_gate.py` requires a non-empty workbook list, at least one matching verdict with non-empty string checks, status `pass`, and a recomputed evidence digest equal to the recorded digest. `record_verdict` and `complete` deep-copy inputs; `complete` returns a copy with `state: "done"`. Refusals raise `VerdictError`; the CLI returns 1 on refusal and 0 on success.
- `omp-plugin/scripts/verification_map_check.py` reports a gap for each missing trigger, evidence rule, or done check. It returns 0 when no gaps exist, 1 when gaps exist, and 2 for missing root, missing `--root`, or a tree with no `SKILL.md` entries.
- `omp-plugin/scripts/work_digest.py` drops later duplicate `sha` values, sorts completed events by `(date, sha, subject)`, sorts and de-duplicates files, and emits `empty_range` when no events remain. It returns 1 for findings and 2 for usage errors or malformed events files; unavailable git produces source `unavailable` with a `git_log_unavailable` finding.
- `omp-plugin/scripts/workbook_retrieval.py` builds retrieval documents only for tools where `runner._tool_workbook(tool)` returns one workbook, ranks by `0.5 * cosine + 0.5 * (score / max_score)`, sorts by descending combined score then tool name, and counts records without two parseable timestamps as skipped in `forecast_report`.

## Connections (what it depends on)

- Most Python files use only the standard library modules they import: `argparse`, `json`, `pathlib`, `re`, `hashlib`, `tempfile`, `subprocess`, and related modules.
- `omp-plugin/scripts/workbook_retrieval.py` inserts its own directory into `sys.path` and imports sibling modules `runner` and `tool_registry`; it reads the registry through `tool_registry.load_registry` and run records under the repo `.gsd` tree via `runner.STATE_ROOT`.
- `omp-plugin/scripts/tool_registry.py` defaults to `omp-plugin/registry/tools.json` under `--repo`; `omp-plugin/scripts/verdict_gate.py` defaults its registry to the sibling `../registry/tools.json` relative to the script.
- `omp-plugin/scripts/ui_capture.py` is the exception to the stdlib pattern in the shown code: `playwright_chromium_status` and `capture_surfaces` import `playwright.sync_api` at runtime and write under `<​repo>/.gsd/<​tool>/runs/<​run_id>/`.
- `omp-plugin/scripts/validate-plugins.sh` depends on filesystem presence under the chosen root, including `plugins`, `gsd-core`, `plugins/pstack/skills/poteto-mode/SKILL.md`, and its `playbooks` directory.
- `omp-plugin/scripts/work_digest.py` can invoke the `git` executable found via `shutil.which` for its live leg; the other shown scripts read local files or directories named by their arguments.

## Review notes (what to check when it changes)

- Preserve exit-code separation: validation or usage errors, findings-based failures, and successful deterministic output are distinct in `thermo_slots.py`, `thread_store.py`, `verification_map_check.py`, and `work_digest.py`.
- Check sorting and de-duplication changes against deterministic output: scope inventory in `thermo_slots.py`, findings in `thread_store.py`, completed events in `work_digest.py`, retrieval ranking in `workbook_retrieval.py`, and JSON key ordering where `sort_keys=[redacted] is used.
- For `tool_registry.py` and `verdict_gate.py`, review schema changes together with cross-field rules: duplicate names or claims, cue namespaces, `state_dir`, verification legs, workbook matching, checks, and evidence-digest recomputation.
- For `ui_capture.py`, verify that absence, missing local targets, and per-surface capture exceptions still produce `INCONCLUSIVE` surfaces with null artifact fields rather than `CAPTURED` entries, and that path segments still reject `..`.
- For `uat_test_plan.py`, test each criterion source in parser order—checklist, criterion heading, table row, and numbered item inside a criteria section—because one line is intended to start at most one criterion and gaps consume identifiers.
- For `validate-plugins.sh`, check both branches of `ALLOW_UNINITIALIZED_SUBMODULES` and the final aggregation through `FAILED` and `MISSING`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/thermo_slots.py`
- `omp-plugin/scripts/thread_store.py`
- `omp-plugin/scripts/tool_registry.py`
- `omp-plugin/scripts/uat_test_plan.py`
- `omp-plugin/scripts/ui_capture.py`
- `omp-plugin/scripts/validate-plugins.sh`
- `omp-plugin/scripts/verdict_gate.py`
- `omp-plugin/scripts/verification_map_check.py`
- `omp-plugin/scripts/work_digest.py`
- `omp-plugin/scripts/workbook_retrieval.py`
