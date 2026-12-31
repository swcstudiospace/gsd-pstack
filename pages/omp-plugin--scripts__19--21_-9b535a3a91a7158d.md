<!-- openwiki:v1 {"module":"omp-plugin/scripts (19/21)","sourcesHash":"4d4a89d6d50d1f81200fc046c44c7f8f6b001af84af2eb5afdff8a044f498531","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/teamkit_gates.py","omp-plugin/scripts/thermo_slots.py","omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py"]} -->
# omp-plugin/scripts (19/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone scripts that run static gates, registry and skill-tree checks, thread and verification scans, slot and test planning, verdict gating, and UI capture.

## Interface

- `omp-plugin/scripts/teamkit_gates.py`: `evaluate(payload)` and `main()` via `--input`, `--json`, `--self-test`; input is a JSON object with `changed_files`, optional `ci_status`, and `done_predicate`.
- `omp-plugin/scripts/thermo_slots.py`: `validate_request(data)`, `build_slot_plan(data, repo)`, and `main()` via `--repo`, `--input-file` or `--branch-ref`/`--scope-path`, `--out`, `--self-test`.
- `omp-plugin/scripts/thread_store.py`: `parse_frontmatter(text)`, `scan_threads(threads_dir, root)`, and `main()` with a positional root or `--root`/`--repo`, `--json`, `--dry-run`, `--self-test`.
- `omp-plugin/scripts/tool_registry.py`: `validate_registry(data)`, `load_registry(path)`, `default_registry_path(repo)`, `tools_by_name(registry)`, `tool_by_suite_entry(registry, suite_entry)`, `self_test()`, and `main()` via `--repo`, `--registry`, `--validate`, `--name`, `--self-test`.
- `omp-plugin/scripts/uat_test_plan.py`: `find_evidence_path(block)`, `parse_criteria(text)`, `classify(criterion)`, `derive_phase(text, filename)`, `build_plan(text, filename, phase_override)`, and `main()` with an input path, `--phase`, `--out`, `--self-test`.
- `omp-plugin/scripts/ui_capture.py`: `parse_surface(spec)`, `target_to_url(target, repo)`, `playwright_chromium_status(force_absent)`, `capture_surfaces(repo, tool, surfaces, run_id, force_absent)`, `normalise_pillar(name, entry, known)`, `build_review_record(run_id, grades, tool)`, and `main()` via `--repo`, `--tool`, `--run-id`, repeatable `--surface`, `--force-absent`, `--self-test`, or a positional target.
- `omp-plugin/scripts/validate-plugins.sh`: takes an optional repo-root argument and checks paths listed in `omp-plugin/required-plugins.txt`.
- `omp-plugin/scripts/verdict_gate.py`: `VerdictError`, `make_verdict(workbook_id, status, evidence_path, checks)`, `record_verdict(record, verdict)`, `entry_workbooks(entry)`, `assert_completable(record, entry)`, `complete(record, entry)`, `load_registry_entry(registry_path, entry_name)`, `self_test()`, and `main()` via `check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]` or `--self-test`.
- `omp-plugin/scripts/verification_map_check.py`: `has_trigger(text)`, `has_evidence_rule(text)`, `has_done_check(text)`, `check_skills_tree(root)`, and `main()` via `--root` or `--self-test`.

## Contracts

- `omp-plugin/scripts/teamkit_gates.py` returns findings sorted and de-duplicated, with gates `deslop`, `compiler`, and `verify_this`; comment-debt findings are `warn`, CI and missing-predicate findings are `error`; `main()` returns `1` only when `compiler` or `verify_this` is false and `2` on `OSError`/`ValueError`.
- `omp-plugin/scripts/thermo_slots.py` rejects non-object requests, unknown keys, blank `branch_ref`, and non-string or blank scope paths with `ValueError`; a valid scope produces one slot for each of `correctness`, `security`, and `maintainability`; missing or empty scope produces empty `slots`, `verdict_tsv_ref: None`, a `thermo/scope-missing` finding, and exit `1`; malformed input exits `2`.
- `omp-plugin/scripts/thread_store.py` emits only records with no findings in `threads`, counts `open` plus `in_progress` as `open`, sorts threads by slug and findings by `(path, code, detail)`, exits `1` when findings exist, and exits `2` when the root or threads directory is missing or unreadable.
- `omp-plugin/scripts/tool_registry.py` reports schema and cross-record violations from `validate_registry`, including duplicate names, duplicate suite entries or cue patterns, invalid cue families or weights, missing verification legs, and `state_dir` values other than `.gsd/<​name>`; `load_registry` raises `ValueError` on unreadable, non-JSON, or invalid data.
- `omp-plugin/scripts/uat_test_plan.py` assigns sequential `TC-001`-style ids in document order, including gaps; empty or unmapped criteria become `gap` cases; `main()` returns `0` after emitting a plan and `1` when the input path is not a file.
- `omp-plugin/scripts/ui_capture.py` uses exit `0` for all surfaces captured, `2` for `INCONCLUSIVE`, and `1` for usage errors; a pillar entry is `GRADED` only with an integer grade from 1 to 4 and a non-empty capture pointer, otherwise the grade is dropped and the status is `INCONCLUSIVE`.
- `omp-plugin/scripts/validate-plugins.sh` runs with `set -euo pipefail`, accumulates failures, prints missing entries, and exits `1` on any failure; uninitialized submodules are treated as failures unless `ALLOW_UNINITIALIZED_SUBMODULES=1`.
- `omp-plugin/scripts/verdict_gate.py` raises `VerdictError` for invalid checks, missing evidence, non-pass status, wrong workbook, empty checks, and digest mismatch; `record_verdict` and `complete` return copies rather than mutating the input record.
- `omp-plugin/scripts/verification_map_check.py` exits `0` when no gaps exist, `1` when gaps exist, and `2` when the root is missing or contains no `SKILL.md` entries.

## Connections

- Most Python files import only the standard library; `omp-plugin/scripts/ui_capture.py` additionally imports `playwright.sync_api` inside `playwright_chromium_status` and `capture_surfaces`.
- `omp-plugin/scripts/tool_registry.py` and `omp-plugin/scripts/verdict_gate.py` read registry JSON, defaulting to `omp-plugin/registry/tools.json`; `omp-plugin/scripts/verdict_gate.py` also hashes evidence files with SHA-256.
- `omp-plugin/scripts/thread_store.py` reads `.planning/threads/*.md` under the supplied root; `omp-plugin/scripts/verification_map_check.py` recursively finds files whose lowercased name is `skill.md` under `--root`.
- `omp-plugin/scripts/thermo_slots.py` checks scope paths against `--repo` without reading file contents and derives refs from SHA-256 digests of canonical JSON.
- `omp-plugin/scripts/ui_capture.py` writes under `.gsd/<​tool>/runs/<​run_id>/`; `omp-plugin/scripts/thermo_slots.py` and `omp-plugin/scripts/uat_test_plan.py` write only when `--out` is given.

## Review notes

- Check deterministic ordering, de-duplication, and digest inputs when changing sorting, canonical JSON, or ref generation in `omp-plugin/scripts/teamkit_gates.py`, `omp-plugin/scripts/thermo_slots.py`, `omp-plugin/scripts/thread_store.py`, and `omp-plugin/scripts/uat_test_plan.py`.
- Check that fail-closed branches still produce the documented finding and exit code for missing scope, missing threads, missing registry entries, stale evidence digests, and absent browser cases.
- Check cue, workbook, and verification-leg cross-validation together in `omp-plugin/scripts/tool_registry.py` and `omp-plugin/scripts/verdict_gate.py`, since both consume the same registry shape.
- Check parser precedence and block folding in `omp-plugin/scripts/uat_test_plan.py` and frontmatter parsing in `omp-plugin/scripts/thread_store.py` when adding line forms or fields.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/teamkit_gates.py`
- `omp-plugin/scripts/thermo_slots.py`
- `omp-plugin/scripts/thread_store.py`
- `omp-plugin/scripts/tool_registry.py`
- `omp-plugin/scripts/uat_test_plan.py`
- `omp-plugin/scripts/ui_capture.py`
- `omp-plugin/scripts/validate-plugins.sh`
- `omp-plugin/scripts/verdict_gate.py`
- `omp-plugin/scripts/verification_map_check.py`
