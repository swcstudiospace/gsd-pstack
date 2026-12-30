<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/18)","sourcesHash":"67cd80b91e66902ef7ea455718f3c0323aa41af6655d7a8ff73211b445161637","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/thermo_slots.py","omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py"]} -->
# omp-plugin/scripts (17/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides inventory, planning, validation, and evidence-gating scripts that emit deterministic machine-readable results without performing the reviews, tests, or completions they describe.

## Interface

All Python files under `omp-plugin/scripts/` are executable CLIs guarded by `if __name__ == "__main__":`, expose `--self-test`, and print JSON unless noted.

`omp-plugin/scripts/thermo_slots.py` exports `validate_request`, `build_slot_plan`, `RUBRIC_SLOTS`, and `RUBRICS`; it accepts `--repo` with either `--input-file` or `--branch-ref`/`--scope-path`, optionally `--out`. `omp-plugin/scripts/thread_store.py` exports `parse_frontmatter` and `scan_threads`; it accepts a positional root or `--root`/`--repo`, plus `--json` and `--dry-run` flags that do not change output. `omp-plugin/scripts/tool_registry.py` exports `validate_registry`, `load_registry`, `default_registry_path`, `tools_by_name`, and `tool_by_suite_entry`; its CLI validates a registry, prints its summary, or prints one tool with `--name`.

`omp-plugin/scripts/uat_test_plan.py` exports `parse_criteria`, `classify`, `derive_phase`, `build_plan`, and `find_evidence_path`; it takes one markdown input and optional `--phase`/`--out`. `omp-plugin/scripts/ui_capture.py` exports `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, and `build_review_record`; its CLI requires `--tool` unless self-testing and takes a target or repeated `--surface`. `omp-plugin/scripts/verdict_gate.py` exports `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, and `load_registry_entry`; its CLI provides `check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]`.

`omp-plugin/scripts/verification_map_check.py` exports `has_trigger`, `has_evidence_rule`, `has_done_check`, and `check_skills_tree`, selected by `--root`. `omp-plugin/scripts/work_digest.py` exports `parse_events`, `build_digest`, and `_git_events` internally, selected by `--events-file` or `--root`. `omp-plugin/scripts/workbook_retrieval.py` exports `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, and `load_run_records`; its CLI uses `--brief` or `--forecast-report`. `omp-plugin/scripts/validate-plugins.sh` takes an optional repository root and prints `PASS`/`FAIL`/`SKIP` lines.

## Contracts

`thermo_slots.py` rejects unknown request keys and empty `branch_ref` or scope entries. A valid scope produces exactly three slots in the fixed `correctness`, `security`, `maintainability` order; any missing or empty scope produces empty `slots`, `verdict_tsv_ref: null`, a `thermo/scope-missing` finding, and exit 1. Malformed input produces an error object on stderr and exit 2. Scope inventory uses filesystem existence only; resolved and missing lists are sorted and deduplicated, and references derive from SHA-256 digests of canonical request data.

`thread_store.py` includes only records with no findings in `threads`, sorts them by slug, and sorts findings by `(path, code, detail)`. It checks frontmatter structure, duplicate keys, `slug` and `status` presence, status membership in `open`/`in_progress`/`resolved`, slug/filename agreement, body references to `.planning/threads/*.md`, and UTF-8 readability. `counts.open` includes both `open` and `in_progress`.

`tool_registry.py` validates the registry schema, duplicate tool names, duplicate `suite_entry` claims, duplicate playbooks, duplicate cue patterns, cue compilation, governed cue families and weights, unallocated families, verification legs, coverage/`ww_task` consistency, and `state_dir == .gsd/<​name>`. `uat_test_plan.py` maps each recognized criterion to exactly one sequential `TC-###` case or gap; gaps consume identifiers. `ui_capture.py` records absent or failed captures as `INCONCLUSIVE` with null evidence fields and exit 2; `build_review_record` drops grades that are invalid, out of range 1–4, unknown, or lacking a capture pointer.

`verdict_gate.py` copies records when adding verdicts or marking them `done`. Completion requires a workbook allowed by the entry, at least one passing verdict, non-empty checks, and a recomputed evidence digest equal to the stored digest. `verification_map_check.py` reports skills missing trigger, evidence-rule, or done-check signals in `gaps`. `work_digest.py` rejects malformed events and impossible dates, keeps the first event for a duplicate SHA, sorts files and events deterministically, and emits `empty_range` when no events remain. `workbook_retrieval.py` builds documents only for tools where `runner._tool_workbook` returns one workbook and ranks by `0.5 * cosine + 0.5 * normalized match score`; forecast rows include percentage error, and records lacking two parseable timestamps are counted as skipped.

## Connections

Most Python scripts use only the standard library. `ui_capture.py` imports Playwright only through `playwright.sync_api` when probing or capturing. `workbook_retrieval.py` inserts its own directory into `sys.path`, then imports sibling `runner` and `tool_registry` modules. `work_digest.py` invokes the `git` executable for its live leg. Filesystem dependencies shown in code include `omp-plugin/registry/tools.json`, `.planning/threads/`, `.gsd/<​tool>/runs/<​run_id>/`, skill trees containing `SKILL.md`, phase verification markdown, workbook markdown under the repository, and `omp-plugin/required-plugins.txt` for `validate-plugins.sh`.

## Review notes

Check exit-code changes separately per script, since 0, 1, and 2 do not have one shared meaning across the directory. Preserve sorted deterministic output, identifier stability, deduplication, path-resolution behaviour, and refusal/failure records. When changing validators, test both accepted and rejected forms, including duplicates, malformed structures, missing files, and boundary values. When changing `ui_capture.py` or `verdict_gate.py`, verify that missing evidence cannot become a pass, a retained grade, or a completable record.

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
