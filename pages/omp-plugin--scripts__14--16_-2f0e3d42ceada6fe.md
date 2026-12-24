<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/16)","sourcesHash":"d74d2e874e1988527e359ab46c17ad911f68043c639a46adc118daf3b5067726","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py","omp-plugin/scripts/thermo_slots.py"]} -->
# omp-plugin/scripts (14/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic suite routing and supporting planning, overlay, synchronisation, and gating utilities for `omp-plugin`.

## Interface

- `omp-plugin/scripts/suite_route.py`: exports `ENTRY_KEYS`, `PRIORITY`, `CONFIDENCE_THRESHOLD`, `SELECTION_LOG_KEYS`, `score_entry()`, `route()`, `route_with_selection()`, `append_selection_log()`, `read_selection_log()`, `self_test()`, and `main()`. Its CLI accepts task text, `--shape`, `--explain`, `--json`, `--log`, and `--self-test`.
- `omp-plugin/scripts/suite_route.ts`: a Node implementation exporting no module API in the shown code; `route()`, `scoreEntry()`, `selfTest()`, and `main()` are file-local. Its CLI accepts task text, `--shape`, `--json`, `--self-test`, and `--help`.
- `omp-plugin/scripts/superpowers_overlay.py`: exports `OverlayError`, `validate_shape()`, `load()`, `skills_for()`, `render()`, `check()`, `flow()`, `has_marker()`, and `main()`, with `check`, `resolve`, `render`, and `flow` subcommands.
- `omp-plugin/scripts/sync_ledger.py`: exports `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`, `validate_key()`, `payload_hash()`, `normalize_items()`, `ledger_state()`, `plan_sync()`, `read_ledger()`, `append_intent()`, `append_confirm()`, `abandon()`, `live_gate()`, `apply_sync()`, `status_report()`, and `main()`, with `status`, `plan`, and `apply` subcommands.
- `omp-plugin/scripts/teamkit_gates.py`: exports `evaluate()` and `main()`, accepting JSON from `--input` or stdin and `--self-test`.
- `omp-plugin/scripts/thermo_slots.py`: exports `validate_request()`, `build_slot_plan()`, `RUBRIC_SLOTS`, `RUBRICS`, and `main()`, accepting `--input-file` or `--branch-ref`/`--scope-path`, plus `--repo`, `--out`, and `--self-test`.

## Contracts

- Both routers sum case-insensitive weighted regex matches, add weight `5` for a bare non-`fallback` entry name, sort by score then `PRIORITY`, and return `fallback` when the best score is below `2`. `route()` in `omp-plugin/scripts/suite_route.py` auto-picks the priority winner on ties.
- `route_with_selection()` raises `TypeError` for non-string input; an explicit bare name wins by earliest match then priority, an exact top tie at or above threshold returns `entry: None` with `mode: "ambiguous"`, and a below-threshold result returns `fallback`. It reports only the top three scores.
- `append_selection_log()` requires a dict, validates nested `scores`/`rivals` item types, creates parent directories, and appends one JSON object with the 15 `SELECTION_LOG_KEYS` in order at `schema_version: 2`. `read_selection_log()` skips blank lines, preserves unknown keys after canonical keys, and raises `ValueError` naming the 1-based line for malformed or non-object lines.
- Router exit codes are `0` for a non-`fallback` selection, `1` for `fallback`, and `2` for argparse usage errors; `--explain` also returns `1` when its entry is `None` or `fallback`.
- `omp-plugin/scripts/superpowers_overlay.py` validates registry shape structurally before filesystem checks. `load()` returns `(None, warnings)` for a missing registry, disabled overlay, missing pack, or missing skills after dropping them; unreadable or shape-invalid registries raise `OverlayError`. `skills_for()` returns attached skills before `always` skills, de-duplicated.
- `omp-plugin/scripts/sync_ledger.py` accepts only three-part keys matching its part regex, hashes canonical JSON payloads, and persists only hashes and identifiers. `plan_sync()` emits `create`, `update`, `noop`, or `reconcile` per desired item. `apply_sync()` is dry-run by default; live mode re-plans under a non-blocking apply lock after `live_gate()`, retries `RateLimited` with bounded exponential backoff up to `MAX_TRIES`, and maps authentication failure to exit `3` with gap records rather than aborting silently mid-list without recording skipped non-`noop` work.
- `omp-plugin/scripts/teamkit_gates.py` returns sorted, de-duplicated findings and `deslop`/`compiler`/`verify_this` booleans; `main()` exits `1` only when `compiler` or `verify_this` is false, and `2` for unreadable or invalid input.
- `omp-plugin/scripts/thermo_slots.py` rejects unknown request keys and empty `branch_ref` or scope entries. A fully resolving scope yields exactly three slots in fixed rubric order; any missing path or an empty scope yields empty `slots`, `verdict_tsv_ref: None`, a `thermo/scope-missing` finding, and exit `1`. Malformed input exits `2` with no plan.

## Connections

- `omp-plugin/scripts/suite_route.py` reads no files except when appending or reading a caller-supplied selection log; its entry table is data embedded in the file, replicated in `omp-plugin/scripts/suite_route.ts`.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, the pack `SKILL.md` files under `<​pack>/skills/`, and `omp-plugin/registry/tools.json`, and consults the `GSD_POTETO_SUPERPOWERS` environment variable.
- `omp-plugin/scripts/sync_ledger.py` uses `fcntl` locking, stores state under `<​root>/.gsd/_sync/`, reads `<​root>/.planning/run-ledger/sync-map.json` read-only, dynamically loads a sibling `integration_gate.py` for sync-map validation, and dynamically loads a caller-supplied client module only in the live `apply` path after the gate passes.
- `omp-plugin/scripts/teamkit_gates.py` and `omp-plugin/scripts/thermo_slots.py` operate only on caller-supplied JSON and, for the latter, file existence under `--repo`; neither reads file contents for scope resolution.

## Review notes

- Check that any pattern, weight, `PRIORITY`, or threshold change is made identically in `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts`, and that their self-test expectations still agree; the Python `--explain`/`--log` and selection-log APIs have no TypeScript counterpart in the shown code.
- Check tie handling carefully: `route()` and `route_with_selection()` intentionally differ on exact ties, so callers must not be switched between them casually.
- Check changes to `SELECTION_LOG_KEYS`, timestamp derivation in `_at_from_ts()`, or legacy-line normalisation against both v1 shapes handled in `read_selection_log()`.
- For `omp-plugin/scripts/sync_ledger.py`, check symlink and root-escape handling in `_state_dir()`, sequence assignment under lock in `_append()`, and that no payload text reaches persisted records.
- For `omp-plugin/scripts/superpowers_overlay.py`, check that audience filtering remains enforced in `validate_shape()` for `always` and `attach`, since `skills_for()` itself only checks membership in `overlay["skills"]`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
- `omp-plugin/scripts/thermo_slots.py`
