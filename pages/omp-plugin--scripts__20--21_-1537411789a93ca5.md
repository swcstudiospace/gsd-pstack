<!-- openwiki:v1 {"module":"omp-plugin/scripts (20/21)","sourcesHash":"916ecd8521643f3ae550d825d411314a27e74a4ee027a7111d053e7992406e46","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/uat_test_plan.py","omp-plugin/scripts/ui_capture.py","omp-plugin/scripts/validate-plugins.sh","omp-plugin/scripts/verdict_gate.py","omp-plugin/scripts/verification_map_check.py","omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_compose.py","omp-plugin/scripts/workbook_retrieval.py","omp-plugin/scripts/workbook_sync.py"]} -->
# omp-plugin/scripts (20/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This collection of standalone scripts in `omp-plugin/scripts` emits plans, digests and gates from repository artefacts, captures UI evidence, and writes workbook metadata without a shared runtime.

## Interface

- `omp-plugin/scripts/uat_test_plan.py`: CLI `input [--phase P] [--out F] [--self-test]`; exported `parse_criteria`, `find_evidence_path`, `classify`, `derive_phase`, `build_plan`, `Criterion`. Prints `{phase, cases}` JSON to stdout or `--out`.
- `omp-plugin/scripts/ui_capture.py`: CLI `[target] [--surface NAME=URL|FILE ...] --tool T [--repo R] [--run-id ID] [--force-absent] [--self-test]`; exported `parse_surface`, `target_to_url`, `playwright_chromium_status`, `capture_surfaces`, `normalise_pillar`, `build_review_record`, constants `PILLARS`, `EXIT_*`, `VIEWPORT`.
- `omp-plugin/scripts/validate-plugins.sh`: `validate-plugins.sh [repo-root]`; no functions exported outside the script.
- `omp-plugin/scripts/verdict_gate.py`: CLI `check RUN_RECORD_JSON ENTRY_NAME [--registry PATH]` and `--self-test`; exported `VerdictError`, `make_verdict`, `record_verdict`, `entry_workbooks`, `assert_completable`, `complete`, `load_registry_entry`.
- `omp-plugin/scripts/verification_map_check.py`: CLI `--root DIR [--self-test]`; exported `has_trigger`, `has_evidence_rule`, `has_done_check`, `check_skills_tree`.
- `omp-plugin/scripts/work_digest.py`: CLI `[--events-file F] [--root DIR] [--self-test]`; exported `_day`, `parse_events`, `build_digest`, `CODES`.
- `omp-plugin/scripts/workbook_compose.py`: CLI `compose WB [WB ...] [--repo DIR] [--runs-dir DIR] [--run-id ID] [--plan-only] [--surfaces F]` and `--self-test`; exported `ComposeError`, `resolve_workbook`, `build_plan`, `compose`, `COMPOSE_TOOL`.
- `omp-plugin/scripts/workbook_retrieval.py`: CLI `[--repo DIR] [--brief TEXT | --forecast-report] [--self-test]`; exported `build_documents`, `retrieve`, `run_shape`, `run_actual_seconds`, `fit_cost_model`, `forecast`, `forecast_report`, `load_run_records`.
- `omp-plugin/scripts/workbook_sync.py`: CLI `--root R --phase N [--workbook NAME|none] [--prompt TEXT] [--registry F] [--self-test]`; exported `Refusal`, `playbook_stem`, `load_registry`, `known_workbooks`, `entry_workbook`, `find_block`, `strip_block`, `render_block`, `apply_block`, `resolve`, `locate_context`, `read_context`, `write_atomic`, `sync`.

All Python entry points run under `if __name__ == "__main__": sys.exit(main())`; each `--self-test` runs tempfile fixtures in-process or via subprocess.

## Contracts

- `omp-plugin/scripts/uat_test_plan.py`: criterion detection is ordered checklist, criterion heading (levels 2–4), table row with ID first cell, then numbered items only inside a criteria section. Every parsed criterion yields exactly one entry in document order with sequential `TC-001`… IDs, gaps included. Empty text, and non-checklist criteria with no status word, become `gap` with `detail`. Headings search status words only in `block[1:]`. `find_evidence_path` prefers the first path-like backtick span over any bare path. Exit 0 when a plan is emitted, 1 when the input file is not a file.
- `omp-plugin/scripts/ui_capture.py`: `parse_surface` and `_require_segment` reject names not matching `^[A-Za-z0-9][A-Za-z0-9._-]*$` or containing `..`. Absent or forced-absent browser files an `INCONCLUSIVE` record with null screenshot fields and returns 2; any non-`CAPTURED` surface makes the run `INCONCLUSIVE`/2; usage errors return 1. In `normalise_pillar`, a non-integer or out-of-range 1–4 grade, unknown pillar, or grade without a non-empty capture string returns grade `None` and status `INCONCLUSIVE`.
- `omp-plugin/scripts/validate-plugins.sh`: runs under `set -euo pipefail`. Missing/empty `omp-plugin/required-plugins.txt`, unresolved entries, missing `SKILL.md`, empty playbooks directory, or missing submodule dirs set `FAILED=1` and exit 1. Uninitialized `plugins`/`gsd-core`/`superpowers` are failures unless `ALLOW_UNINITIALIZED_SUBMODULES=1`, when they print `SKIP`.
- `omp-plugin/scripts/verdict_gate.py`: `make_verdict` requires non-empty `workbook_id`, status `pass`/`fail`, non-empty string checks, and an existing evidence file, hashing its bytes. `record_verdict` and `complete` deep-copy and do not mutate inputs. `assert_completable` raises `VerdictError` for no workbooks, no verdicts, wrong workbook, empty checks, non-`pass` status, or no passing verdict whose recomputed digest matches; `complete` then sets `state: done`. CLI exit 0/1.
- `omp-plugin/scripts/verification_map_check.py`: discovers files whose lowercased name equals `skill.md`, sorted by relative path. Unreadable files read as empty text. Output entries and gaps are sorted by skill; exit 0 if no gaps, 1 if gaps, 2 for missing/non-directory root or zero entries.
- `omp-plugin/scripts/work_digest.py`: `parse_events` requires non-empty `sha`/`subject`, a real `YYYY-MM-DD` date (via `_day`), and string file lists; duplicate SHAs keep the first event. Output is sorted by `(date, sha, subject)` with sorted-unique files. Exit 0 non-empty, 1 for `empty_range`/`git_log_unavailable`, 2 for malformed or unreadable events file or non-directory root.
- `omp-plugin/scripts/workbook_compose.py`: `build_plan` requires at least two distinct workbooks, exactly one contract per workbook with verdict `ok`, a playbook confined inside the repo, and records both playbook and entry-point SHA-256. `compose` requires `--run-id` unless `--plan-only`; on `save_run` failure it unlinks the just-created record and raises `ComposeError`, or raises a distinct error if the file still exists. Exit 0/1/2 for composed/refused/usage.
- `omp-plugin/scripts/workbook_retrieval.py`: only tools with exactly one workbook from `runner._tool_workbook` become documents. `retrieve` combines `0.5 * cosine + 0.5 * (score / max_score)` and sorts by descending combined score then tool name. `forecast_report` skips records with fewer than two parseable timestamps and counts them; exit 0/1/2.
- `omp-plugin/scripts/workbook_sync.py`: only the trailing begin/end block (file ends with end marker ignoring trailing whitespace, begin starts a line, no end marker between) is replaced; otherwise a block is appended. Writes go through `write_atomic`; unchanged bytes produce no write. Symlinked `.planning`, `phases`, phase dir or `CONTEXT.md`, ambiguous or escaping phase dirs raise `Refusal`. Exit 0 written/unchanged, 1 missing phase dir, 2 usage/symlink/escape, 3 degraded with `chosen: none` still written.

## Connections

- Stdlib-only at import time: `omp-plugin/scripts/uat_test_plan.py`, `omp-plugin/scripts/verdict_gate.py`, `omp-plugin/scripts/verification_map_check.py`, `omp-plugin/scripts/work_digest.py` (plus `git` subprocess in the live leg).
- `omp-plugin/scripts/ui_capture.py` imports `playwright.sync_api` lazily inside `playwright_chromium_status` and `capture_surfaces`.
- `omp-plugin/scripts/workbook_compose.py` inserts its own directory on `sys.path` and imports sibling `contract_registry`, `run_record`, `tool_registry`; it creates records only via `run_record.create_run`/`save_run`.
- `omp-plugin/scripts/workbook_retrieval.py` imports sibling `runner` and `tool_registry`, and reads run records under `runner.STATE_ROOT`.
- `omp-plugin/scripts/workbook_sync.py` imports sibling `fsio` for atomic writes and lazily imports `suite_route.route_with_selection`; it reads `registry/tools.json` and `docs/workbook-routing.md` by default.
- `omp-plugin/scripts/validate-plugins.sh` depends on `omp-plugin/required-plugins.txt` and the `plugins`, `gsd-core`, `superpowers` trees; `omp-plugin/scripts/verdict_gate.py` defaults to `../registry/tools.json` relative to itself.

## Review notes

- Parser/classifier changes in `omp-plugin/scripts/uat_test_plan.py`: check precedence order, criteria-section level re-anchoring, continuation folding, and that gaps still consume IDs.
- `omp-plugin/scripts/ui_capture.py`: check segment validation happens before any directory creation, listeners are removed in `finally`, and no path emits a pass status on refusal.
- `omp-plugin/scripts/verdict_gate.py`: check each bypass (wrong workbook, empty checks, fail, tampered/missing evidence) still raises a distinct `VerdictError`, and digests are recomputed at gate time.
- `omp-plugin/scripts/workbook_compose.py`: check rollback removes only the record created by the failing call and surfaces the still-standing case, and digests bind the resolved, fragment-stripped paths.
- `omp-plugin/scripts/workbook_sync.py`: check trailing-block detection against mid-file markers, byte preservation outside the block, symlink checks, and the 8 MiB/`ROUTE_TEXT_LIMIT` limits.
- `omp-plugin/scripts/workbook_retrieval.py`, `omp-plugin/scripts/work_digest.py`, `omp-plugin/scripts/verification_map_check.py`: check deterministic sorting, duplicate handling, and exit-code mapping for empty, missing and malformed inputs.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/uat_test_plan.py`
- `omp-plugin/scripts/ui_capture.py`
- `omp-plugin/scripts/validate-plugins.sh`
- `omp-plugin/scripts/verdict_gate.py`
- `omp-plugin/scripts/verification_map_check.py`
- `omp-plugin/scripts/work_digest.py`
- `omp-plugin/scripts/workbook_compose.py`
- `omp-plugin/scripts/workbook_retrieval.py`
- `omp-plugin/scripts/workbook_sync.py`
