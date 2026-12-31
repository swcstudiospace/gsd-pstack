<!-- openwiki:v1 {"module":"omp-plugin/scripts (20/21)","sourcesHash":"91fd7c1942ef029421ebf44fc55277436b8498bf4a9aa36295634fbb7ebed736","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/work_digest.py","omp-plugin/scripts/workbook_retrieval.py","omp-plugin/scripts/workbook_sync.py","omp-plugin/scripts/workbook_verifier.py","omp-plugin/scripts/workbook_versions.py","omp-plugin/scripts/workflow_forensics.py"]} -->
# omp-plugin/scripts (20/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone workbook, digest, retrieval, versioning, and planning-forensics utilities over repository files and JSON state.

## Interface

- `omp-plugin/scripts/work_digest.py`: CLI via `main()` with `--events-file`, `--root`, `--self-test`; library functions `parse_events(raw)` and `build_digest(events, source)`; prints sorted JSON digest with `by_day`, `changed_files`, `completed`, `findings`, `source`.
- `omp-plugin/scripts/workbook_retrieval.py`: `build_documents(repo, registry)`, `retrieve(repo, registry, brief, top=3)`, `run_shape(record)`, `run_actual_seconds(record)`, `fit_cost_model(samples)`, `forecast(coefficients, shape)`, `forecast_report(records)`, `load_run_records(repo)`; CLI `main()` supports `--brief`, `--forecast-report`, `--repo`, `--self-test`.
- `omp-plugin/scripts/workbook_sync.py`: `resolve(...)`, `find_block(text)`, `strip_block(text)`, `render_block(result)`, `apply_block(text, block)`, `known_workbooks(tools, doc_text)`, `entry_workbook(tools, entry)`, `locate_context(root, phase)`, `sync(root, phase, workbook, prompt, ...)`; CLI `main()` requires `--root` and `--phase`, with `--workbook`, `--prompt`, `--registry`, `--self-test`.
- `omp-plugin/scripts/workbook_verifier.py`: exports in `__all__`: `WorkbookError`, `VerdictError`, `DEFAULT_REGISTRY`, `DEFAULT_REPO_ROOT`, `discover_workbooks(entry, registry_path=None)`, `resolve_workbook_path(wb, repo_root=None)`, `run_workbook_checks(workbook_id, evidence_path, checks)`, `verify_and_complete(record, entry, workbook_id, evidence_path, checks)`, `self_test()`, `main()`; CLI supports `discover ENTRY` and `--self-test`.
- `omp-plugin/scripts/workbook_versions.py`: `WorkbookVersions` with `register(name, content)`, `promote_canary(name, version, fraction=...)`, `promote_stable(name)`, `rollback(name)`, `status(name)`, `promotion_log()`, `resolve(name, routing_key)`; plus `VersionError`, `exercise(store_path)`, `self_test()`, `main()` with `--exercise`, `--store`, `--self-test`.
- `omp-plugin/scripts/workflow_forensics.py`: `check_root(root, events_path=None, events_label=None)`, `parse_events(raw)`, `ForensicsError`, `CODES`; CLI `main()` supports `--root`, `--events-file`, `--self-test`.

## Contracts

- `omp-plugin/scripts/work_digest.py`: `parse_events` rejects non-list payloads, non-object events, missing/blank `sha`/`subject`, invalid dates, and non-string `files` with `ValueError`; duplicate `sha` keeps first occurrence; `build_digest` sorts by `(date, sha, subject)` and adds `empty_range` when empty; `main` returns 0 only when no findings, 1 for findings, 2 for missing root or unreadable/malformed events file.
- `omp-plugin/scripts/workbook_retrieval.py`: `retrieve` ranks by `0.5*cosine + 0.5*(score/max_score)` and sorts by descending `combined`, then tool name; `_tfidf` guards empty corpora/documents with `max(...,1)`; `fit_cost_model` returns zeros for no samples; `forecast` floors at `0.0`; `forecast_report` counts records with fewer than two parseable timestamps as skipped.
- `omp-plugin/scripts/workbook_sync.py`: explicit `--workbook none` skips registry reading; explicit names must match `NAME_RE` before lookup; unknown names, unavailable registry, or unavailable router produce `chosen: none` with degraded exit 3; `locate_context` raises `Refusal` for symlinked `.planning`, `phases`, phase dir, or `CONTEXT.md`, ambiguous phase dirs, escapes, and non-regular `CONTEXT.md`; `apply_block` preserves preceding bytes and only replaces a trailing well-formed block.
- `omp-plugin/scripts/workbook_verifier.py`: `discover_workbooks` raises `WorkbookError` for unknown entries or empty/invalid workbook lists; `resolve_workbook_path` strips `#fragment`, resolves relative ids under `repo_root`, and raises `WorkbookError` if the target does not exist; `run_workbook_checks` validates inputs before running checks, runs all checks, treats exceptions as failures; `verify_and_complete` propagates `VerdictError` from the gate.
- `omp-plugin/scripts/workbook_versions.py`: `_load` raises `VersionError` for malformed store shape, unregistered stable/canary/history references, invalid `next`, malformed version metadata, invalid canary fractions, or non-sequential promotion log; `register` refuses duplicate content hashes and invalid names; `promote_canary` refuses unknown versions, the current stable, and fractions outside `(0,1]`; `promote_stable` requires a canary; `rollback` requires at least two history entries.
- `omp-plugin/scripts/workflow_forensics.py`: `check_root` always returns `diagnosis: []`; anomalies use only codes in `CODES` and are sorted by `(code, path, detail)`; `parse_events` raises `ForensicsError` unless each event is an object with integer `seq`/`id`; `main` returns 2 for missing root/events file or malformed events, 1 when anomalies exist, else 0.

## Connections

All shown scripts use Python standard library modules. `omp-plugin/scripts/work_digest.py` optionally shells out to `git log --no-merges --name-only` via `subprocess`. `omp-plugin/scripts/workbook_retrieval.py` inserts its script directory into `sys.path` and imports sibling `runner` and `tool_registry`, reads registry data, workbook files, and `.gsd` run records via `runner.STATE_ROOT`. `omp-plugin/scripts/workbook_sync.py` imports sibling `fsio` for atomic writes, lazily imports sibling `suite_route`, and reads `registry/tools.json` plus `docs/workbook-routing.md` by default. `omp-plugin/scripts/workbook_verifier.py` loads sibling `verdict_gate.py` by path at import time and re-exports its `VerdictError`. `omp-plugin/scripts/workbook_versions.py` persists one JSON store with atomic replace and optional `fcntl` locking. `omp-plugin/scripts/workflow_forensics.py` reads `.planning/ROADMAP.md`, `STATE.md`, `phases/*`, and an optional JSON events file.

## Review notes

Check exit-code changes against each `main()` and self-test. Check `find_block`/`apply_block` for byte-preservation and marker-position edge cases in `omp-plugin/scripts/workbook_sync.py`. Check path and symlink rejection in `locate_context`. Check that `omp-plugin/scripts/workbook_verifier.py` still fails closed when `verdict_gate.py` is missing or lacks required callables. Check store validation and locking in `omp-plugin/scripts/workbook_versions.py` when changing persisted fields. Check deterministic sorting and duplicate handling in `omp-plugin/scripts/work_digest.py` and `omp-plugin/scripts/workflow_forensics.py`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/work_digest.py`
- `omp-plugin/scripts/workbook_retrieval.py`
- `omp-plugin/scripts/workbook_sync.py`
- `omp-plugin/scripts/workbook_verifier.py`
- `omp-plugin/scripts/workbook_versions.py`
- `omp-plugin/scripts/workflow_forensics.py`
