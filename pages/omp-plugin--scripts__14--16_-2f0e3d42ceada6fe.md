<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/16)","sourcesHash":"f30c825827d98f3c3819c6646e4f1e9cafbc35a545716d5df704138b49066f23","sourceSha":"a27f4780465019231808fae3e22b9c55210ce05e","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py","omp-plugin/scripts/thermo_slots.py"]} -->
# omp-plugin/scripts (14/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides standalone routing, overlay, synchronisation, and static-gate scripts for suite dispatch and review planning in `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/suite_route.py`: exports `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `self_test`, and `main`; CLI accepts task text, `--shape`, `--explain`, `--json`, `--log`, and `--self-test`.
- `omp-plugin/scripts/suite_route.ts`: exports no library API in the shown code; internal `scoreEntry`, `route`, `selfTest`, and `main` implement task text, `--shape`, `--json`, `--self-test`, and `--help` forms.
- `omp-plugin/scripts/superpowers_overlay.py`: exports `OverlayError`, `validate_shape`, `load`, `skills_for`, `has_marker`, `render`, `check`, `flow`, and `main`; CLI subcommands are `check`, `resolve`, `render`, and `flow`, plus `--self-test`.
- `omp-plugin/scripts/sync_ledger.py`: exports `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`, `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, `status_report`, and `main`; CLI subcommands are `status`, `plan`, and `apply`, plus `--self-test`.
- `omp-plugin/scripts/teamkit_gates.py`: exports `evaluate` and `main`; CLI accepts `--input`, `--json`, and `--self-test`.
- `omp-plugin/scripts/thermo_slots.py`: exports `validate_request`, `build_slot_plan`, and `main`; CLI accepts `--repo`, `--input-file`, `--branch-ref`, `--scope-path`, `--out`, and `--self-test`.

## Contracts

- Both suite routers score case-insensitive regex patterns per entry, add weight `5` for a bare entry name, sort by score descending then `PRIORITY` order, and use `CONFIDENCE_THRESHOLD = 2`; below that, `route` returns the `fallback` entry. `omp-plugin/scripts/suite_route.py` additionally returns `explicit` for a bare-name hit, `ambiguous` with `entry: None` for a tied top score at or above threshold, `autonomous` for a clear winner, and `fallback` below threshold.
- `omp-plugin/scripts/suite_route.py` selection logging writes one JSON line per call, creates parent directories, normalises records to the `SELECTION_LOG_KEYS` field order with `schema_version: 2`, and raises `TypeError` for non-dict records or non-dict `scores`/`rivals` items; `read_selection_log` skips blank lines and raises `ValueError` naming the 1-based line number for malformed or non-object lines.
- `omp-plugin/scripts/superpowers_overlay.py` `validate_shape` requires `schema_version` integer `1`, boolean `enabled`, kebab-case `pack`, non-empty `precedence`, `skills`/`excluded` disjointness, `audience` in `worker`/`orchestrator`, single-line `iron_law`, and 1–6 directives of at most 300 chars; `always` and `attach` references must be known `worker` skills, and `flow` steps must be unique. `load` returns `(None, [])` for a missing registry, disabled registry, or off env switch, returns `(None, warnings)` when the pack directory is absent, drops skills whose `SKILL.md` is missing with warnings, and raises `OverlayError` for unreadable or shape-invalid registries.
- `omp-plugin/scripts/sync_ledger.py` requires keys of three colon-separated parts matching `^[a-z0-9][a-z0-9_-]{0,40}$`, hashes payloads as SHA-256 of sorted-key compact JSON, rejects duplicate keys and non-dict payloads, and validates ledger records by kind against hash, remote-id, and reason regexes. `plan_sync` emits `create`, `update`, `noop`, or `reconcile` per item in input order. `apply_sync` makes no client calls and no writes when `dry_run` is true; a live run requires `live_gate` to pass, re-plans under `_ApplyLock`, retries `RateLimited` up to `MAX_TRIES = 4` with capped exponential backoff, and maps `AuthError` to exit `3` with a gap record.
- `omp-plugin/scripts/teamkit_gates.py` `evaluate` rejects non-object input and non-list or non-dict `changed_files`; `deslop` is false when any warn-severity marker or commented-out-code finding exists, `compiler` is false when the supplied `ci_status` yields a failure summary, and `verify_this` is false when `done_predicate` is missing or blank. Findings are sorted by `(file, _line, id, summary)`, de-duplicated, and returned without `_line`.
- `omp-plugin/scripts/thermo_slots.py` `validate_request` rejects unknown keys and requires non-empty `branch_ref` and a list of non-empty `scope_paths` strings. `build_slot_plan` emits exactly three slots in `RUBRICS` order only when every scope path resolves to a regular file under `--repo`; otherwise it returns empty `slots`, `verdict_tsv_ref: None`, and one `thermo/scope-missing` finding.

## Connections

- `omp-plugin/scripts/suite_route.py` imports only `argparse`, `json`, `re`, `sys`, `time`, `datetime`, `pathlib`, and `typing`; `omp-plugin/scripts/suite_route.ts` imports nothing and uses `RegExp`, `Map`, `JSON`, and `process`.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, compares declared skills against `<​pack>/skills/<​skill>/SKILL.md`, and reads `omp-plugin/registry/tools.json` in `check`.
- `omp-plugin/scripts/sync_ledger.py` reads and writes only under `<​root>/.gsd/_sync/` for ledger state, reads `<​root>/.planning/run-ledger/sync-map.json` in `live_gate`, dynamically loads sibling `integration_gate.py`, and calls only the injected client's `lookup`, `create`, and `update` methods.
- `omp-plugin/scripts/teamkit_gates.py` operates solely on the caller-supplied JSON payload; its self-test invokes the same script via `subprocess`.
- `omp-plugin/scripts/thermo_slots.py` checks scope-path existence under `--repo` without reading file contents and derives `packet_ref` and `verdict_tsv_ref` from SHA-256 digests of the canonical request.

## Review notes

- Check that `_ENTRIES`/`ENTRIES`, `PRIORITY`, and the appended bare-name pattern stay identical between `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts`; the TypeScript file has no `route_with_selection`, `--explain`, or `--log` path.
- Check exit-code changes per file: suite routers use `0`/`1`/`2`, `omp-plugin/scripts/superpowers_overlay.py` uses `0`/`1`/`2`, `omp-plugin/scripts/sync_ledger.py` also uses `3` for degraded live applies, `omp-plugin/scripts/teamkit_gates.py` returns `1` only for `compiler` or `verify_this`, and `omp-plugin/scripts/thermo_slots.py` returns `1` when findings are present and `2` for malformed input.
- Check any change to `CONFIDENCE_THRESHOLD`, pattern weights, or `PRIORITY` against both self-test suites, which encode watch-versus-land and milestone cases.
- Check `omp-plugin/scripts/sync_ledger.py` changes for the intent-before-create/update ordering in `_execute` and the re-plan inside `_run_live`, and `omp-plugin/scripts/thermo_slots.py` changes for sorted de-duplication of resolved and missing scope paths.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
- `omp-plugin/scripts/thermo_slots.py`
