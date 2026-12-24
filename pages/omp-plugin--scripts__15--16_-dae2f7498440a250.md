<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/16)","sourcesHash":"4c06d458078e07ffe9d7ad73f6d8e1845858eea2c23a3773c1f80880645ca025","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py"]} -->
# omp-plugin/scripts (15/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone validators, read-only scanners, and capture or gating helpers for thread records, tool contracts, verification evidence, and run completion under `omp-plugin/scripts/`.

## Interface

- `omp-plugin/scripts/thread_store.py` exports `parse_frontmatter` and `scan_threads`; its `main` CLI accepts a positional root, `--root`, `--repo`, `--json`, `--dry-run`, and `--self-test`, and prints JSON to stdout.
- `omp-plugin/scripts/tool_registry.py` exports `validate_registry`, `load_registry`, `default_registry_path`, `tools_by_name`, `tool_by_suite_entry`, `TOOL_SCHEMA`, and `REGISTRY_SCHEMA`; its `main` supports `--repo`, `--registry`, `--validate`, `--name`, and `--self-test`.
- `omp-plugin/scripts/uat_test_plan.py` exports `Criterion`, `parse_criteria`, `classify`, `find_evidence_path`, `derive_phase`, and `build_plan`; its `main` takes one input file plus `--phase`, `--out`, and `--self-test`.
- `omp-plugin/scripts/ui_capture.py` exports `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, `build_review_record`, and `PILLARS`; its `main` takes `--repo`, `--tool`, `--run-id`, repeated `--surface`, `--force-absent`, `--self-test`, and an optional positional target.
- `omp-plugin/scripts/verdict_gate.py` exports `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, and `load_registry_entry`; its CLI provides `check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]` and `--self-test`.
- `omp-plugin/scripts/verification_map_check.py` exports `has_trigger`, `has_evidence_rule`, `has_done_check`, and `check_skills_tree`; its `main` requires `--root` unless `--self-test` is used.
- `omp-plugin/scripts/work_digest.py` exports `parse_events` and `build_digest`; its `main` accepts `--events-file`, `--root`, and `--self-test` and prints JSON to stdout.
- `omp-plugin/scripts/workbook_retrieval.py` exports `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, and `load_run_records`; its `main` accepts `--repo`, `--brief`, `--forecast-report`, and `--self-test`.
- `omp-plugin/scripts/validate-plugins.sh` is a Bash script taking an optional repo-root argument; it prints `PASS`, `FAIL`, or `SKIP` lines and a final summary line.

## Contracts

- `omp-plugin/scripts/thread_store.py` excludes any record with a finding from `threads`, sorts valid threads by `slug`, sorts findings by `(path, code, detail)`, counts `open` plus `in_progress` as `open`, and returns exit `1` when findings exist and `2` when the root or threads directory is missing or not a directory.
- `omp-plugin/scripts/tool_registry.py` rejects duplicate tool names, duplicate non-null `suite_entry` values, duplicate cue patterns, duplicate playbooks, unknown or unused cue families, disallowed cue weights, invalid cue regexes, and any `state_dir` not equal to `.gsd/<​name>`; `load_registry` raises `ValueError` for unreadable files, invalid JSON, or validation errors.
- `omp-plugin/scripts/uat_test_plan.py` emits one case per parsed criterion in document order with sequential `TC-001`-style ids; gaps consume ids, empty text becomes `gap`, and unreadable input exits `1` while a successfully emitted plan exits `0`.
- `omp-plugin/scripts/ui_capture.py` returns exit `2` with an `INCONCLUSIVE` record when the browser is absent, forced absent, a local target is missing, or capture fails; `normalise_pillar` drops any grade that is not an integer `1`–`4` with a non-empty capture pointer to `INCONCLUSIVE`.
- `omp-plugin/scripts/verdict_gate.py` raises `VerdictError` unless a verdict cites an entry workbook, has non-empty string checks, has status `pass`, and has an `evidence_digest` that recomputes from the current evidence file; `complete` returns a deep copy with `state` set to `done`.
- `omp-plugin/scripts/verification_map_check.py` exits `0` only when every discovered `SKILL.md` entry has trigger, evidence rule, and done check; gaps exit `1`, and missing root, missing `--root`, or no entries exit `2`.
- `omp-plugin/scripts/work_digest.py` dedupes events by first `sha`, sorts completed events by `(date, sha, subject)`, emits `empty_range` for no events, and returns `2` for malformed event files or nonexistent `--root`.
- `omp-plugin/scripts/workbook_retrieval.py` builds documents only for tools where `runner._tool_workbook` returns one workbook, blends cosine and normalized runner score as `0.5 * cosine + 0.5 * (score / max_score)`, and reports forecast error in `forecast_report` rather than omitting it.
- `omp-plugin/scripts/validate-plugins.sh` sets `FAILED=1` on any unresolved required path, missing skill file, empty playbooks directory, or missing submodule directory; empty submodule directories become `SKIP` only when `ALLOW_UNINITIALIZED_SUBMODULES=1`.

## Connections

- `omp-plugin/scripts/workbook_retrieval.py` inserts its own directory into `sys.path` and imports `runner` and `tool_registry`; other Python files use only the standard library except `omp-plugin/scripts/ui_capture.py`, which imports `playwright.sync_api` lazily inside `playwright_chromium_status` and `capture_surfaces`.
- `omp-plugin/scripts/thread_store.py`, `omp-plugin/scripts/uat_test_plan.py`, `omp-plugin/scripts/verification_map_check.py`, and `omp-plugin/scripts/work_digest.py` read files from disk and write nothing outside `--self-test` tempfile fixtures, except `omp-plugin/scripts/uat_test_plan.py` writes when `--out` is given.
- `omp-plugin/scripts/ui_capture.py` writes screenshots, `accessibility.txt`, `console-network.json`, and `record.json` under `.gsd/<​tool>/runs/<​run_id>/`; `omp-plugin/scripts/verdict_gate.py` reads registry JSON from `omp-plugin/registry/tools.json` by default.
- `omp-plugin/scripts/work_digest.py` shells out to `git log --no-merges --name-only` via `subprocess` when no `--events-file` is supplied; `omp-plugin/scripts/validate-plugins.sh` reads `omp-plugin/required-plugins.txt` and checks paths under the repo root.

## Review notes

- Check exit-code changes against every caller-visible branch, especially `2` versus `1` in `omp-plugin/scripts/thread_store.py`, `omp-plugin/scripts/verification_map_check.py`, and `omp-plugin/scripts/work_digest.py`, and `2` versus `1` versus `0` in `omp-plugin/scripts/ui_capture.py`.
- Check sorting and determinism when changing output construction in `omp-plugin/scripts/thread_store.py`, `omp-plugin/scripts/work_digest.py`, `omp-plugin/scripts/verification_map_check.py`, and `omp-plugin/scripts/workbook_retrieval.py`.
- Check that new registry fields or cue rules update both `TOOL_SCHEMA`/`REGISTRY_SCHEMA` and the cross-tool checks in `omp-plugin/scripts/tool_registry.py`, since schema validation alone does not enforce uniqueness or allocation.
- Check that `omp-plugin/scripts/verdict_gate.py` still recomputes digests at gate time and that `omp-plugin/scripts/ui_capture.py` still files an `INCONCLUSIVE` record instead of omitting output when capture is unavailable.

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
