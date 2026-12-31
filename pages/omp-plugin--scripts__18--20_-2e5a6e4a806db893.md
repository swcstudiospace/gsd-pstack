<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/20)","sourcesHash":"4d4a89d6d50d1f81200fc046c44c7f8f6b001af84af2eb5afdff8a044f498531","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/teamkit_gates.py","omp-plugin/scripts/thermo_slots.py","omp-plugin/scripts/thread_store.py","omp-plugin/scripts/tool_registry.py","omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py"]} -->
# omp-plugin/scripts (18/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides standalone gate, planning, registry, and capture scripts under `omp-plugin/scripts` that take caller-supplied or filesystem input and emit deterministic JSON or records without a shared runtime.

## Interface

- `omp-plugin/scripts/teamkit_gates.py`: `evaluate(payload)` and CLI `--input`/`--json`/`--self-test`; reads JSON from a file or stdin, writes `{findings, gates}` for `deslop`, `compiler`, and `verify_this`.
- `omp-plugin/scripts/thermo_slots.py`: `validate_request(data)`, `build_slot_plan(data, repo)`, and CLI `--repo`, `--input-file` or `--branch-ref`/`--scope-path`, `--out`, `--self-test`; emits a three-rubric slot plan.
- `omp-plugin/scripts/thread_store.py`: `parse_frontmatter(text)`, `scan_threads(threads_dir, root)`, and CLI positional `path` or `--root`/`--repo`, `--json`, `--dry-run`, `--self-test`; emits `{threads, counts, findings}`.
- `omp-plugin/scripts/tool_registry.py`: `validate_registry(data)`, `load_registry(path)`, `default_registry_path(repo)`, `tools_by_name(registry)`, `tool_by_suite_entry(registry, suite_entry)`, and CLI `--repo`, `--registry`, `--validate`, `--name`, `--self-test`.
- `omp-plugin/scripts/uat_test_plan.py`: `Criterion`, `find_evidence_path(block)`, `parse_criteria(text)`, `classify(criterion)`, `derive_phase(text, filename)`, `build_plan(text, filename, phase_override)`, and CLI positional input, `--phase`, `--out`, `--self-test`.
- `omp-plugin/scripts/ui_capture.py`: `parse_surface(spec)`, `target_to_url(target, repo)`, `playwright_chromium_status(force_absent)`, `capture_surfaces(repo, tool, surfaces, run_id, force_absent)`, `normalise_pillar(...)`, `build_review_record(...)`, and CLI `--repo`, `--tool`, `--run-id`, repeatable `--surface`, `--force-absent`, optional positional target, `--self-test`.
- `omp-plugin/scripts/validate-plugins.sh`: optional repo-root argument; checks paths listed in the registry file it loads.
- `omp-plugin/scripts/verdict_gate.py`: `VerdictError`, `make_verdict(...)`, `record_verdict(record, verdict)`, `entry_workbooks(entry)`, `assert_completable(record, entry)`, `complete(record, entry)`, `load_registry_entry(...)`, and CLI `check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]` or `--self-test`.
- `omp-plugin/scripts/verification_map_check.py`: `has_trigger(text)`, `has_evidence_rule(text)`, `has_done_check(text)`, `check_skills_tree(root)`, and CLI `--root`, `--self-test`.

## Contracts

- `omp-plugin/scripts/teamkit_gates.py`: non-object input or malformed `changed_files` raises `ValueError`; deslop findings are `warn` only and do not change the exit code; compiler or `verify_this` failure exits 1; invalid input exits 2; findings are sorted and deduplicated.
- `omp-plugin/scripts/thermo_slots.py`: unknown request keys, blank `branch_ref`, or non-string/blank scope paths are rejected; a valid scope yields exactly one slot per rubric in fixed order; missing paths or an empty scope yields empty `slots`, `verdict_tsv_ref: null`, a `thermo/scope-missing` finding, and exit 1; malformed input exits 2.
- `omp-plugin/scripts/thread_store.py`: records with any finding are excluded from `threads`; `counts.open` includes `open` and `in_progress`; findings cover `bad_frontmatter`, `missing_field`, `invalid_status`, `slug_mismatch`, `dangling_ref`, and `unreadable_record`; exits 0, 1, or 2 for valid, findings, or missing/unreadable threads directory.
- `omp-plugin/scripts/tool_registry.py`: `validate_registry` returns all violations; it enforces schema fields, unique tool names and suite entries, unique cue patterns, governed cue families and weights, `state_dir == .gsd/<​name>`, and at least one verification leg; `load_registry` raises `ValueError` on unreadable, non-JSON, or invalid data.
- `omp-plugin/scripts/uat_test_plan.py`: each parsed criterion produces exactly one case or `gap` entry with sequential `TC-001` identifiers; gaps are emitted rather than dropped; successful emission exits 0 even with gaps or missing kinds; unreadable input exits 1.
- `omp-plugin/scripts/ui_capture.py`: absent or forced-absent Playwright/Chromium, missing local targets, or capture failure produce `INCONCLUSIVE` surfaces and exit 2; usage errors exit 1; all surfaces captured exits 0; a pillar grade without a capture pointer, an invalid grade, or an unknown pillar is normalised to `INCONCLUSIVE` with the grade dropped.
- `omp-plugin/scripts/validate-plugins.sh`: missing or empty list, unresolved entries, or missing skill/playbook/submodule paths set failure and exit 1; uninitialized submodules are skipped only when `ALLOW_UNINITIALIZED_SUBMODULES=1`.
- `omp-plugin/scripts/verdict_gate.py`: completion requires a pass verdict from an entry workbook, with non-empty checks and an evidence digest that recomputes from the current file bytes; missing, wrong-workbook, empty-check, fail, or stale-digest verdicts raise `VerdictError`; `record_verdict` and `complete` return copies without mutating the input record.
- `omp-plugin/scripts/verification_map_check.py`: each discovered `SKILL.md` gets trigger, evidence-rule, and done-check booleans; incomplete entries appear in `gaps`; exits 0 when complete, 1 with gaps, and 2 for a missing root or no skill entries.

## Connections

- Most Python scripts use only the standard library; `omp-plugin/scripts/ui_capture.py` is the exception, importing Playwright inside its probe and capture paths and writing under `.gsd/<​tool>/runs/<​run_id>/`.
- `omp-plugin/scripts/tool_registry.py` and `omp-plugin/scripts/verdict_gate.py` both consume `omp-plugin/registry/tools.json`; the latter also resolves workbook identifiers from an entry's `verification.playbooks`, `verification.artefacts`, and `verification.ww_task`, or from a plain `workbooks` list.
- `omp-plugin/scripts/thermo_slots.py` checks scope-path existence under `--repo` without reading file contents and derives `packet_ref` and `verdict_tsv_ref` from SHA-256 digests of the canonical request.
- `omp-plugin/scripts/thread_store.py` reads `.planning/threads/*.md` under the supplied root; `omp-plugin/scripts/verification_map_check.py` recursively reads `SKILL.md` files under `--root`; `omp-plugin/scripts/validate-plugins.sh` reads `omp-plugin/required-plugins.txt` and checks `plugins/pstack/skills/poteto-mode/` paths.
- Several scripts embed `--self-test` fixtures using `tempfile` and `subprocess` to exercise the CLI in a child process.

## Review notes

- Check exit-code changes separately from gate or finding changes, especially warn-only deslop debt in `omp-plugin/scripts/teamkit_gates.py` and gap-bearing success in `omp-plugin/scripts/uat_test_plan.py`.
- Check sorting, deduplication, and digest inputs when output shape changes; several outputs promise determinism from sorted keys, sorted paths, or canonical JSON.
- Check fail-closed paths remain intact: unresolved thermo scope, invalid registry state directories or cue allocations, stale verdict digests, and inconclusive UI captures without a browser.
- Check parser boundary cases for comment markers, frontmatter, criterion headings, table rows, and skill-file name casing, since classification is regex- and phrase-driven.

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
