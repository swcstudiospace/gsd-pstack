<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/16)","sourcesHash":"d926ea845579ea3b233ccc252d6ed9ae7b443425586bd6234a11cbd5c72d0e38","sourceSha":"942753960d0f360b5c1b2dd47bbca73b1366acef","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py","omp-plugin/scripts/thermo_slots.py"]} -->
# omp-plugin/scripts (14/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic routing, overlay, synchronisation, and static gate/planning utilities for suite dispatch and review workflows.

## Interface

- `omp-plugin/scripts/suite_route.py` exports `ENTRY_KEYS`, `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `self_test`, and `main`; its CLI accepts task text, `--shape`, `--json`, `--self-test`, `--explain`, and `--log`.
- `omp-plugin/scripts/suite_route.ts` is the Node counterpart with `scoreEntry`, `route`, `selfTest`, and `main` driven by `process.argv`; it supports task text, `--shape`, `--json`, `--self-test`, and `--help`, without `--explain` or `--log`.
- `omp-plugin/scripts/superpowers_overlay.py` exports `OverlayError`, `validate_shape`, `load`, `skills_for`, `render`, `check`, `flow`, `has_marker`, and `main` with `check`, `resolve`, `render`, and `flow` subcommands.
- `omp-plugin/scripts/sync_ledger.py` exports `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`, `validate_key`, `payload_hash`, `normalize_items`, `plan_sync`, `apply_sync`, `live_gate`, `status_report`, ledger append helpers, and `main` with `status`, `plan`, and `apply`.
- `omp-plugin/scripts/teamkit_gates.py` exports `evaluate` and `main`; the CLI reads JSON from `--input` or stdin.
- `omp-plugin/scripts/thermo_slots.py` exports `validate_request`, `build_slot_plan`, and `main`; input comes from `--input-file` or `--branch-ref`/`--scope-path` flags.

## Contracts

- Both suite routers score weighted regex cues, break ties by a fixed `PRIORITY` list, require score ≥ `CONFIDENCE_THRESHOLD = 2`, otherwise return `fallback`, and score cues only over `cue_head` truncated to `MAX_CUE_CHARS = 4096` with a word-boundary cut, while bare entry names search the full text. In `omp-plugin/scripts/suite_route.py`, `route_with_selection` returns `explicit` for a bare entry name, `ambiguous` with `entry: None` on a top-score tie, `autonomous` for a clear winner, and `fallback` below threshold; `route` always auto-picks the priority winner.
- `omp-plugin/scripts/suite_route.py:append_selection_log` writes one JSON line with the 15 `SELECTION_LOG_KEYS` in order at `schema_version: 2`, creating parent directories; `read_selection_log` normalises v1/v2 lines, skips blanks, preserves unknown keys, and raises `ValueError` naming the 1-based line number for malformed or non-object lines.
- `omp-plugin/scripts/superpowers_overlay.py:validate_shape` enforces schema version 1, boolean `enabled`, kebab-case names, bounded one-line directives, worker-only `always`/`attach` references, and unique flow steps; `load` returns `None` when the registry is missing, disabled, switched off via `GSD_POTETO_SUPERPOWERS`, or the pack directory is absent, drops missing skills with warnings, and raises `OverlayError` for malformed registries. `check` additionally cross-validates pack contents, frontmatter names, verbatim iron laws, and registry tools.
- `omp-plugin/scripts/sync_ledger.py` validates keys as three `^[a-z0-9][a-z0-9_-]{0,40}$` parts, hashes payloads as SHA-256 of canonical JSON, and folds ledger records into `create`/`update`/`noop`/`reconcile` actions. `apply_sync` is dry-run by default; a live run requires `live_gate` to validate `.planning/run-ledger/sync-map.json` via the sibling gate module with non-null `h4_resume`, holds a non-blocking apply lock, re-plans under it, retries `RateLimited` with bounded backoff, degrades on `AuthError` (exit 3), and records only hashes and ids in `.gsd/_sync/ledger.jsonl`.
- `omp-plugin/scripts/teamkit_gates.py:evaluate` requires a JSON object, emits `warn` deslop findings, sets `compiler` false on CI failure text, sets `verify_this` false when `done_predicate` is blank, deduplicates and sorts findings by `(file, line, id)`, and exits 1 only for compiler or verify failures.
- `omp-plugin/scripts/thermo_slots.py:build_slot_plan` emits exactly three slots (correctness, security, maintainability) with SHA-256-derived refs only when every scope path resolves to a regular file inside `--repo`; otherwise it returns empty slots, `verdict_tsv_ref: null`, and a `thermo/scope-missing` finding. Malformed requests exit 2.

## Connections

- `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts` duplicate the `_ENTRIES`/`ENTRIES` table, `PRIORITY`, and threshold; the Python version additionally depends on the filesystem for `--log` writes.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, `omp-plugin/registry/tools.json`, and `<​pack>/skills/<​skill>/SKILL.md` files.
- `omp-plugin/scripts/sync_ledger.py` depends on an injected client with `lookup`/`create`/`update`, on `integration_gate.py` beside it for sync-map validation, and on `fcntl` locking; it imports no transport module.
- `omp-plugin/scripts/teamkit_gates.py` and `omp-plugin/scripts/thermo_slots.py` operate only on caller-supplied JSON and, for the latter, file existence under `--repo`; both use only the standard library.

## Review notes

- Check parity of entry tables, weights, `PRIORITY`, and self-test cases between `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts`; the TypeScript version truncates by code points via a `u`-flag regex, and any pattern change must preserve the atomic-lookahead chain form.
- When changing scoring, test explicit-name precedence, tied scores, below-threshold fallback, truncation at 4096 characters, and watch-vs-land phrasing.
- When changing the selection log, preserve key order, v1 normalisation, and the append-only single-line write; when changing sync logic, test reconcile-after-crash, lock contention, and the live-gate refusal paths.
- When changing overlay, gate, or slot logic, verify deterministic output (sorted keys/findings, digest refs), fail-closed behaviour on missing scope or pack files, and exit codes 0/1/2 (plus 3 for degraded sync).

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
- `omp-plugin/scripts/thermo_slots.py`
