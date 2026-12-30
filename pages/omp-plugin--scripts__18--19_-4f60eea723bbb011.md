<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/19)","sourcesHash":"67cd80b91e66902ef7ea455718f3c0323aa41af6655d7a8ff73211b445161637","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/thermo_slots.py","omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py"]} -->
# omp-plugin/scripts (18/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone inventory, validation, planning, and evidence-capture tools for reviews, thread records, tool registration, testing, and run completion.

## Interface

- `omp-plugin/scripts/thermo_slots.py` exports `validate_request`, `build_slot_plan`, `RUBRIC_SLOTS`, `RUBRICS`, and `main`; its CLI and `_self_test` call the planner.
- `omp-plugin/scripts/thread_store.py` exports `parse_frontmatter`, `scan_threads`, and `main` for scanning thread records.
- `omp-plugin/scripts/tool_registry.py` exports `validate_registry`, `load_registry`, `default_registry_path`, `tools_by_name`, `tool_by_suite_entry`, `TOOL_SCHEMA`, `REGISTRY_SCHEMA`, and `main`.
- `omp-plugin/scripts/uat_test_plan.py` exports `Criterion`, `find_evidence_path`, `parse_criteria`, `classify`, `derive_phase`, `build_plan`, and `main`.
- `omp-plugin/scripts/ui_capture.py` exports `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, `build_review_record`, and `main`.
- `omp-plugin/scripts/validate-plugins.sh` is a Bash entry point using internal `pass`, `fail`, `skip`, and `submodule_uninitialized` helpers.
- `omp-plugin/scripts/verdict_gate.py` exports `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, `load_registry_entry`, and `main`.
- `omp-plugin/scripts/verification_map_check.py` exports `has_trigger`, `has_evidence_rule`, `has_done_check`, `check_skills_tree`, and `main`.
- `omp-plugin/scripts/work_digest.py` exports `parse_events`, `build_digest`, and `main`.
- `omp-plugin/scripts/workbook_retrieval.py` exports `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, `load_run_records`, and `main`.

## Contracts

- `omp-plugin/scripts/thermo_slots.py` rejects unknown request keys, blank `branch_ref`, and blank scope entries. Unresolved or empty scope returns empty `slots`, `verdict_tsv_ref: null`, one `thermo/scope-missing` finding, and exit `1`; malformed input returns exit `2`. Valid scope produces one slot for each fixed rubric, in fixed order.
- `omp-plugin/scripts/thread_store.py` excludes records with findings from `threads`, sorts threads by slug and findings by path, code, and detail, and counts `open` plus `in_progress` as open. It returns `0`, `1`, or `2` for valid, invalid, and usage-error cases respectively.
- `omp-plugin/scripts/tool_registry.py` checks schema shape plus duplicate names, duplicate suite entries and cue patterns, state directories of the form `.gsd/<​name>`, verification legs, governed cue families and weights, and unallocated families.
- `omp-plugin/scripts/uat_test_plan.py` assigns sequential `TC-001`-style ids in document order, including gaps. Empty or unmapped criteria become `gap` cases; unreadable input exits `1`, while emitted plans exit `0`.
- `omp-plugin/scripts/ui_capture.py` records surfaces as `INCONCLUSIVE` and returns `2` when browser capture is unavailable or a surface fails. `normalise_pillar` drops grades that are invalid or lack a capture pointer and marks them `INCONCLUSIVE`.
- `omp-plugin/scripts/validate-plugins.sh` runs under `set -euo pipefail`, accumulates failures, exits `1` when any check fails, and treats empty submodule directories as failures unless `ALLOW_UNINITIALIZED_SUBMODULES=1`.
- `omp-plugin/scripts/verdict_gate.py` requires a non-empty workbook id, `pass` or `fail` status, and non-empty checks when creating verdicts. Completion requires a passing verdict from an allowed workbook whose evidence digest recomputes from the current file bytes.
- `omp-plugin/scripts/verification_map_check.py` returns `1` when any skill lacks a trigger, evidence rule, or done check, and `2` when the root is missing or contains no skill files.
- `omp-plugin/scripts/work_digest.py` keeps the first event for a duplicate SHA, sorts completed events and files, returns `1` for empty or unavailable sources, and `2` for malformed events or missing roots.
- `omp-plugin/scripts/workbook_retrieval.py` ranks retrieval results by combined cosine and match score, sorting ties by tool name; its forecast report includes scored and skipped run counts.

## Connections

- Most Python files use only the standard library and filesystem inputs. `omp-plugin/scripts/ui_capture.py` additionally imports Playwright lazily during browser probing and capture.
- `omp-plugin/scripts/workbook_retrieval.py` imports sibling modules `runner` and `tool_registry` by inserting its own directory into `sys.path`.
- `omp-plugin/scripts/tool_registry.py` defaults to `omp-plugin/registry/tools.json`; `omp-plugin/scripts/verdict_gate.py` defaults to the sibling registry path derived from its own file location.
- `omp-plugin/scripts/thread_store.py` reads `.planning/threads/*.md`, `omp-plugin/scripts/validate-plugins.sh` reads `omp-plugin/required-plugins.txt`, and `omp-plugin/scripts/ui_capture.py` writes run records under `.gsd/<​tool>/runs/<​run_id>/`.
- `omp-plugin/scripts/work_digest.py` invokes `git log --no-merges --name-only` when no events file is supplied.

## Review notes

- Check deterministic ordering, digest inputs, sorted JSON output, and exit-code changes in every modified script.
- Check path handling where user-supplied names become filesystem paths, especially scope paths, surface names, tool names, and run ids.
- When registry fields change, update schema, cross-field validation, fixtures, and consumers together.
- When parsers change, verify boundary lines, duplicate keys or events, missing fields, malformed rows, and self-test fixtures.
- For evidence-related changes, verify behavior when files are missing, unreadable, changed after recording, or lack timestamps or capture pointers.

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
