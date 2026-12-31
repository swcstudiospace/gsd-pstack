<!-- openwiki:v1 {"module":"omp-plugin/scripts (19/20)","sourcesHash":"67cd80b91e66902ef7ea455718f3c0323aa41af6655d7a8ff73211b445161637","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/thermo_slots.py","omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py"]} -->
# omp-plugin/scripts (19/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone planning, validation, capture, and reporting tools for reviews, thread records, tool registries, verification, UI evidence, verdicts, and work summaries.

## Interface

- `omp-plugin/scripts/thermo_slots.py`: exports `validate_request`, `build_slot_plan`, and `main`; CLI accepts `--repo`, `--input-file` or `--branch-ref`/`--scope-path`, `--out`, and `--self-test`.
- `omp-plugin/scripts/thread_store.py`: exports `parse_frontmatter`, `scan_threads`, and `main`; CLI accepts a positional root, `--root`, or `--repo`, plus `--json`, `--dry-run`, and `--self-test`.
- `omp-plugin/scripts/tool_registry.py`: exports `TOOL_SCHEMA`, `REGISTRY_SCHEMA`, `validate_registry`, `load_registry`, `default_registry_path`, `tools_by_name`, `tool_by_suite_entry`, and `main`; CLI supports `--validate`, `--name`, and `--self-test`.
- `omp-plugin/scripts/uat_test_plan.py`: exports `find_evidence_path`, `parse_criteria`, `classify`, `derive_phase`, `build_plan`, and `main`; CLI takes one markdown input, `--phase`, `--out`, and `--self-test`.
- `omp-plugin/scripts/ui_capture.py`: exports `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, `build_review_record`, and `main`; CLI takes `--repo`, `--tool`, `--run-id`, repeatable `--surface`, `--force-absent`, and `--self-test`.
- `omp-plugin/scripts/validate-plugins.sh`: takes an optional repository root and checks paths listed by the registry text file.
- `omp-plugin/scripts/verdict_gate.py`: exports `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, `load_registry_entry`, and `main`; CLI provides `check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]` and `--self-test`.
- `omp-plugin/scripts/verification_map_check.py`: exports `has_trigger`, `has_evidence_rule`, `has_done_check`, `check_skills_tree`, and `main`; CLI requires `--root` unless `--self-test` is used.
- `omp-plugin/scripts/work_digest.py`: exports `parse_events`, `build_digest`, and `main`; CLI accepts `--events-file`, `--root`, and `--self-test`.
- `omp-plugin/scripts/workbook_retrieval.py`: exports `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, `load_run_records`, and `main`; CLI accepts `--brief`, `--forecast-report`, `--repo`, and `--self-test`.

## Contracts

- `omp-plugin/scripts/thermo_slots.py`: a valid scope produces exactly three slots in rubric order `correctness`, `security`, `maintainability`; missing, escaping, directory, absent, or empty scope paths produce empty slots, a null verdict reference, a `thermo/scope-missing` finding, and exit 1; malformed requests exit 2 with no plan; packet and verdict references are SHA-256-derived from canonical request data.
- `omp-plugin/scripts/thread_store.py`: only records without findings appear in `threads`, sorted by slug; `open` counts `open` plus `in_progress`; findings are sorted by path, code, and detail; exits are 0 for no findings, 1 for findings, and 2 when the root or threads directory is absent or unreadable.
- `omp-plugin/scripts/tool_registry.py`: validation enforces schema types, required fields, unique tool names, unique non-null suite entries, unique duplicate-free playbooks within a tool, verification having a playbook, artefact, or WW task, coverage consistency with `ww_task`, `state_dir` equal to `.gsd/<​name>`, compilable unique cue patterns, governed cue families and weights, allocation of every cue family, and `cue_namespace.version` equal to 1; `load_registry` raises `ValueError` for unreadable, non-JSON, or invalid registries.
- `omp-plugin/scripts/uat_test_plan.py`: criterion detection is ordered checklist, criterion heading, UAT table row, then numbered item inside a criteria section; every detected criterion becomes one sequential `TC-001`-style entry including gaps; empty or unmapped criteria become `gap` entries with `detail`; exit 0 means a plan was emitted, including gaps, and exit 1 means the input file was not found.
- `omp-plugin/scripts/ui_capture.py`: absent Playwright Chromium, forced absence, missing local targets, or per-surface capture failures produce `INCONCLUSIVE` surfaces and exit 2; a successful run-level record is `CAPTURED` only when every surface is `CAPTURED`; pillar grades must be integer 1–4 with a non-empty capture pointer or are normalised to `INCONCLUSIVE` with grade `None`; tool, run-id, and surface names must match the segment pattern without `..`.
- `omp-plugin/scripts/validate-plugins.sh`: exits 1 if the list file is missing or empty, any listed path does not resolve, the poteto-mode skill is missing or empty, the playbooks directory has no markdown playbooks, or `plugins` or `gsd-core` is absent; empty submodule cases are skipped only when `ALLOW_UNINITIALIZED_SUBMODULES=1`, otherwise they fail.
- `omp-plugin/scripts/verdict_gate.py`: `make_verdict` requires non-empty workbook id, status `pass` or `fail`, non-empty string checks, and a readable evidence file, and stores its current SHA-256 digest; completion requires a pass verdict from an entry workbook with non-empty checks whose evidence digest recomputes from current file bytes; `record_verdict` and `complete` return deep copies and do not mutate their input record.
- `omp-plugin/scripts/verification_map_check.py`: each discovered `skill.md` file, matched case-insensitively, is reported with trigger, evidence-rule, and done-check booleans; missing pieces are listed in `gaps`; exits are 0 when complete, 1 when gaps exist, and 2 for missing root, missing `--root`, or no discovered entries.
- `omp-plugin/scripts/work_digest.py`: events require non-empty `sha` and `subject` and a valid calendar day; duplicate `sha` values keep the first event; `completed`, `changed_files`, and `by_day` are sorted deterministically; empty ranges produce `empty_range` and exit 1; malformed or unreadable event files and nonexistent roots exit 2; unavailable live git produces source `unavailable`, a `git_log_unavailable` finding, and exit 1.
- `omp-plugin/scripts/workbook_retrieval.py`: retrieval documents are built only for tools with exactly one workbook; ranking combines `0.5 * cosine + 0.5 * (score / max_score)` and sorts by descending combined score then tool name; forecast fitting uses least squares over `[1, nodes, edges, depth]`, skips records without two parseable timestamps, counts skipped runs, and reports mean absolute percentage error when rows exist.

## Connections

- Most Python files use only the standard library; `omp-plugin/scripts/ui_capture.py` additionally imports `playwright.sync_api` when probing or capturing.
- `omp-plugin/scripts/thermo_slots.py` reads only path existence under `--repo` and writes only stdout or the `--out` file.
- `omp-plugin/scripts/thread_store.py` reads `.planning/threads/*.md` under the selected root, or `threads/*.md` when the root itself is `.planning`.
- `omp-plugin/scripts/tool_registry.py` defaults to `omp-plugin/registry/tools.json` under `--repo`; `omp-plugin/scripts/verdict_gate.py` defaults to the sibling `../registry/tools.json`; `omp-plugin/scripts/workbook_retrieval.py` loads that registry and reads workbook files and `.gsd` run records.
- `omp-plugin/scripts/workbook_retrieval.py` inserts its own directory into `sys.path` and calls `runner._tool_workbook`, `runner.score_tool`, `runner.STATE_ROOT`, `runner._fixture_registry`, `tool_registry.tools_by_name`, and `tool_registry.load_registry` as shown.
- `omp-plugin/scripts/ui_capture.py` writes screenshots, accessibility text, console/network logs, and `record.json` under `.gsd/<​tool>/runs/<​run_id>/`.
- `omp-plugin/scripts/work_digest.py` either reads `--events-file` JSON or runs `git log --no-merges --name-only` against `--root` with a 60-second timeout.
- `omp-plugin/scripts/validate-plugins.sh` reads `omp-plugin/required-plugins.txt` and checks `plugins/pstack/skills/poteto-mode/SKILL.md`, its `playbooks` directory, and the `plugins` and `gsd-core` directories.

## Review notes

- Check deterministic output after changes: sorted keys, sorted deduplicated paths or findings, fixed rubric and pillar order, sequential UAT ids, and absence of timestamps where the code constructs hashes or run ids from inputs.
- Check fail-closed paths separately from happy paths: scope escape and missing files, malformed registry or events JSON, invalid frontmatter, dangling thread references, empty verification legs, stale evidence digests, absent browser, missing git, empty skills trees, and uninitialized submodules.
- Check exit-code changes against callers’ expectations, especially 0/1/2 distinctions, error JSON on stderr versus plan or record JSON on stdout, and cases where exit 0 still includes gaps or missing UAT kinds.
- Check path-boundary logic in `_resolve_scope`, `_require_segment`, `target_to_url`, `_threads_dir`, `default_registry_path`, and registry `state_dir` comparisons.
- Check parser precedence and boundary cases in `parse_criteria`, `parse_frontmatter`, `find_evidence_path`, `_day`, and the git-log record splitting, because order changes alter emitted records.
- Run each changed script’s built-in `--self-test` and at least one CLI invocation for success, finding/failure, and usage-error cases; for `omp-plugin/scripts/ui_capture.py`, also verify the forced-absent record shape without requiring a browser.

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
