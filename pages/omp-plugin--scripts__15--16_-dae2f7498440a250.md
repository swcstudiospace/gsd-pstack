<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/16)","sourcesHash":"e1d389f0a3c608ebf1e67fb324f38225408d11fcf5c0d969e0e04a2c73d222e9","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py"]} -->
# omp-plugin/scripts (15/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts for scanning planning records, validating tool metadata, emitting test plans, capturing UI evidence, and gating run completion.

## Interface (exported names and what calls them)

- `omp-plugin/scripts/thread_store.py`: `parse_frontmatter`, `scan_threads`; CLI via `main` with positional/`--root`/`--repo`, `--json`, `--dry-run`, `--self-test`. Called from its own `__main__` and subprocess self-test.
- `omp-plugin/scripts/tool_registry.py`: `validate_registry`, `load_registry`, `default_registry_path`, `tools_by_name`, `tool_by_suite_entry`; CLI via `main` with `--repo`, `--registry`, `--validate`, `--name`, `--self-test`.
- `omp-plugin/scripts/uat_test_plan.py`: `Criterion`, `find_evidence_path`, `parse_criteria`, `classify`, `derive_phase`, `build_plan`; CLI via `main` with input, `--phase`, `--out`, `--self-test`.
- `omp-plugin/scripts/ui_capture.py`: `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, `build_review_record`; CLI via `main` with `--repo`, `--tool`, `--run-id`, repeatable `--surface`, positional target, `--force-absent`, `--self-test`.
- `omp-plugin/scripts/validate-plugins.sh`: bash entry point taking optional repo-root argument; reads environment variable `ALLOW_UNINITIALIZED_SUBMODULES`.
- `omp-plugin/scripts/verdict_gate.py`: `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, `load_registry_entry`; CLI via `main` with `check RUN ENTRY [--registry PATH]` or `--self-test`.
- `omp-plugin/scripts/verification_map_check.py`: `has_trigger`, `has_evidence_rule`, `has_done_check`, `check_skills_tree`; CLI via `main` with `--root`, `--self-test`.
- `omp-plugin/scripts/work_digest.py`: `parse_events`, `build_digest`; CLI via `main` with `--events-file`, `--root`, `--self-test`.
- `omp-plugin/scripts/workbook_retrieval.py`: `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, `load_run_records`; CLI via `main` with `--repo`, `--brief`, `--forecast-report`, `--self-test`.

## Contracts (invariants and failure behaviour the code enforces)

- `omp-plugin/scripts/thread_store.py`: only `*.md` files are scanned; `threads` contains only records with no findings, sorted by `slug`, `findings` sorted by `(path, code, detail)`. Valid statuses are `open`, `in_progress`, `resolved`; `counts.open` includes `in_progress`. Invalid frontmatter, missing `slug`/`status`, slug/filename mismatch, dangling `.planning/threads/` references, and unreadable UTF-8 produce findings and exclusion. Exit `0` valid, `1` findings, `2` missing/unreadable root or threads directory with JSON error on stderr.
- `omp-plugin/scripts/tool_registry.py`: `TOOL_SCHEMA`/`REGISTRY_SCHEMA` require all tool fields; `validate_registry` additionally enforces unique names and `suite_entry` claims, unique cue patterns, compiled cue regexes, cue family/weight membership against `cue_namespace`, `state_dir == .gsd/<​name>`, at least one verification leg, `ww_task`/`coverage` consistency, duplicate playbook rejection, and rejection of every declared family left unused. `load_registry` raises `ValueError` for unreadable, non-JSON, or invalid data. Exit `1` on validation/lookup failure, `0` otherwise.
- `omp-plugin/scripts/uat_test_plan.py`: each parsed criterion produces exactly one sequential `TC-001`... entry in document order, including `gap` entries; classification is first-match deterministic. Empty text becomes `gap`; unchecked checklist becomes `missing`; other forms require status words to avoid `gap`. Evidence prefers backticked path-like tokens over bare paths. Exit `0` when a plan is emitted, `1` for missing input.
- `omp-plugin/scripts/ui_capture.py`: surface, tool, and run-id segments must match `[A-Za-z0-9][A-Za-z0-9._-]*` without `..`. Absent Playwright/Chromium, forced by `--force-absent` or `UI_CAPTURE_NO_BROWSER=1`, writes `INCONCLUSIVE` surfaces with null artefact paths and exits `2`; per-surface capture failures also become `INCONCLUSIVE`. Exit `0` only if every surface is `CAPTURED`, `1` for usage errors. `normalise_pillar` drops non-integer or out-of-range `1..4` grades and grades without a capture pointer to `INCONCLUSIVE`.
- `omp-plugin/scripts/validate-plugins.sh`: exits `1` if `omp-plugin/required-plugins.txt` is missing/empty, any entry does not resolve, the poteto-mode `SKILL.md` or playbooks are absent, or `plugins`/`gsd-core` directories are absent; empty submodule trees only skip when `ALLOW_UNINITIALIZED_SUBMODULES=1`, otherwise they fail. Exits `0` only after all checks pass.
- `omp-plugin/scripts/verdict_gate.py`: `make_verdict` requires non-empty workbook id, status `pass`/`fail`, non-empty check names, and an existing evidence file, hashing its bytes. `record_verdict` deep-copies and does not mutate its input. `assert_completable`/`complete` require a `pass` verdict citing a workbook from `entry_workbooks`, with non-empty checks and a currently recomputed matching digest; otherwise `VerdictError` is raised and CLI `check` exits `1`.
- `omp-plugin/scripts/verification_map_check.py`: discovers files whose `name.lower() == "skill.md"`, sorts entries by skill, and emits `gaps` for missing trigger, evidence rule, or done check as detected by phrase/heading/frontmatter matching. Exit `0` complete, `1` gaps, `2` missing root or no entries.
- `omp-plugin/scripts/work_digest.py`: `parse_events` requires non-empty `sha`/`subject`, parseable calendar date, and string file lists; duplicate `sha` keeps the first event. `build_digest` sorts by `(date, sha, subject)`, deduplicates and sorts files, and emits `empty_range` when empty. Malformed or unreadable events files exit `2`; empty range or unavailable live `git log` exits `1` with `git_log_unavailable`.
- `omp-plugin/scripts/workbook_retrieval.py`: documents are built only for tools with exactly one workbook via `runner._tool_workbook`; ranking blends `0.5 * cosine + 0.5 * (score / max_score)` and sorts by `(-combined, tool)`. `forecast_report` skips records without two parseable timestamps and reports `mean_abs_pct_error` (or `None`).

## Connections (what it depends on)

- Filesystem inputs: `.planning/threads/*.md`, `omp-plugin/registry/tools.json`, phase `VERIFICATION`/UAT markdown, skills trees containing `SKILL.md`, `omp-plugin/required-plugins.txt`, upstream `plugins`/`gsd-core` trees, `.gsd/<​tool>/runs/` records, and run-record/evidence files.
- Internal imports: `omp-plugin/scripts/workbook_retrieval.py` imports sibling `runner` (for `_tool_workbook`, `score_tool`, `STATE_ROOT`, `_fixture_registry`) and `omp-plugin/scripts/tool_registry.py` (for `tools_by_name`, `load_registry`, `REGISTRY_REL`).
- External tools: `omp-plugin/scripts/work_digest.py` invokes `git log --no-merges` via `shutil.which("git")`; `omp-plugin/scripts/ui_capture.py` imports Playwright only in `playwright_chromium_status` and `capture_surfaces` and launches Chromium. Others shown use Python standard library or bash utilities (`ls`, `printf`, `tr`).

## Review notes (what to check when it changes)

- Preserve deterministic ordering and exact exit codes: sorted threads/findings, sequential `TC-` ids, sorted JSON keys, and the `0`/`1`/`2` distinctions per script.
- Check that any new finding, status, kind, coverage, pillar, or cue rule is enforced in both the schema/validator and the corresponding `--self-test` fixtures.
- For `omp-plugin/scripts/verdict_gate.py` and `omp-plugin/scripts/ui_capture.py`, verify refusal paths still produce records without claiming success: wrong workbook, stale digest, empty checks, absent browser, and ungraded or capture-less pillars.
- For `omp-plugin/scripts/validate-plugins.sh`, test populated, empty, and absent submodule states with and without `ALLOW_UNINITIALIZED_SUBMODULES=1`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/thread_store.py`
- `omp-plugin/scripts/tool_registry.py`
- `omp-plugin/scripts/uat_test_plan.py`
- `omp-plugin/scripts/ui_capture.py`
- `omp-plugin/scripts/validate-plugins.sh`
- `omp-plugin/scripts/verdict_gate.py`
- `omp-plugin/scripts/verification_map_check.py`
- `omp-plugin/scripts/work_digest.py`
- `omp-plugin/scripts/workbook_retrieval.py`
