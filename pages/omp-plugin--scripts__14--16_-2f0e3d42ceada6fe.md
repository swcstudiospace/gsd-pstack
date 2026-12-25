<!-- openwiki:v1 {"module":"omp-plugin/scripts (14/16)","sourcesHash":"3df4e1e1784a11aadcfaf690156f654f45dd5f4b0893f97f7fa8346ccb299789","sourceSha":"bb8098b86cec64e4b1a7d341081e4c8b750297c5","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py","omp-plugin/scripts/thermo_slots.py"]} -->
# omp-plugin/scripts (14/16)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides deterministic command-line routing, validation, and planning scripts for the omp-plugin suite workflows.

## Interface

- `omp-plugin/scripts/suite_route.py`: CLI (`main`, exit 0 selected / 1 fallback / 2 usage) plus `route`, `route_with_selection`, `score_entry`, `entry_hits`, `cue_head`, `append_selection_log`, `read_selection_log`, `self_test`, and `ENTRY_KEYS`; invoked with task text, `--shape`, `--explain`, or `--self-test`, optionally `--json` and `--log`.
- `omp-plugin/scripts/suite_route.ts`: Node twin exposing internal `route`, `scoreEntry`, `cueHead`, `selfTest`, and `main` via `process.argv`; supports task text, `--shape`, `--json`, and `--self-test` only.
- `omp-plugin/scripts/superpowers_overlay.py`: `validate_shape`, `load`, `skills_for`, `render`, `check`, `flow`, `has_marker`, and `OverlayError`; CLI subcommands `check`, `resolve`, `render`, and `flow`.
- `omp-plugin/scripts/sync_ledger.py`: `plan_sync`, `apply_sync`, `ledger_state`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `status_report`, and exceptions `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`; CLI subcommands `status`, `plan`, and `apply`.
- `omp-plugin/scripts/teamkit_gates.py`: `evaluate` plus CLI reading `--input` (or stdin) and `--self-test`.
- `omp-plugin/scripts/thermo_slots.py`: `validate_request` and `build_slot_plan`; CLI via `--input-file` or `--branch-ref`/`--scope-path`, optional `--out`.

## Contracts

- Routing in both suite routers sums case-insensitive regex weights per entry, breaks ties by fixed `PRIORITY`, and returns `fallback` when the best score is below `CONFIDENCE_THRESHOLD = 2`. Cue patterns see only `cue_head` (at most `MAX_CUE_CHARS = 4096` characters, truncated at a word boundary); bare entry-name patterns search the full text and add weight 5.
- `route_with_selection` in `omp-plugin/scripts/suite_route.py` raises `TypeError` for non-string input, returns mode `explicit` for the earliest bare entry name, `ambiguous` with `entry: None` for a tied top score at or above threshold, `fallback` below threshold, and otherwise `autonomous`. `route` instead picks the priority-first entry on ties.
- `append_selection_log` requires a dict record, normalises `scores` and `rivals` entries, writes one JSON line with keys in `SELECTION_LOG_KEYS` order and `schema_version: 2`, and creates parent directories. `read_selection_log` skips blank lines, preserves unknown keys after canonical keys, and raises `ValueError` naming the 1-based line number for malformed or non-object lines.
- `omp-plugin/scripts/superpowers_overlay.py`: `validate_shape` enforces `schema_version` 1, boolean `enabled`, kebab-case names, 1–6 one-line directives of at most 300 chars, no skill in both `skills` and `excluded`, and worker-only skills in `always`/`attach`. `load` raises `OverlayError` for unreadable or invalid registry data, returns `(None, [])` when absent, disabled, or switched off via `GSD_POTETO_SUPERPOWERS`, returns `(None, [warning])` when the pack directory is absent, and drops skills whose `SKILL.md` is missing with warnings. `check` returns findings including unclassified or missing pack skills and unknown registry tools.
- `omp-plugin/scripts/sync_ledger.py`: keys must be three colon-separated parts matching `^[a-z0-9][a-z0-9_-]{0,40}$`; duplicate keys and malformed items raise `SyncError`. Ledger records are validated by kind (`intent`, `confirm`, `abandon`) with hash, remote-id, and reason patterns. `plan_sync` is pure and emits `create`, `update`, `noop`, or `reconcile`. `apply_sync` makes no client calls or writes in dry-run (the default), refuses with `projection_only` when `live_gate` fails, retries `RateLimited` up to `MAX_TRIES = 4` with capped exponential backoff, degrades on `AuthError` (gap lines, exit 3), and re-plans under a non-blocking apply lock.
- `omp-plugin/scripts/teamkit_gates.py`: `evaluate` raises `ValueError` for non-object input or malformed `changed_files`. Gates are `deslop` (false on any comment-debt finding), `compiler` (false on CI failure text), and `verify_this` (false on missing or blank `done_predicate`); exit is 1 only when `compiler` or `verify_this` fails, 2 on invalid input.
- `omp-plugin/scripts/thermo_slots.py`: `validate_request` rejects unknown keys and empty `branch_ref` or scope entries. `build_slot_plan` emits exactly three slots in `RUBRIC_SLOTS` order when every scope path resolves to a regular file under `--repo`; otherwise it emits empty `slots`, `verdict_tsv_ref: None`, and one `thermo/scope-missing` finding, with exit 1. Malformed input exits 2 with no plan.

## Connections

- Both suite routers hard-code parallel entry tables, `PRIORITY`, and thresholds; workbook and `done_check` values are string fields referencing `command-suite.md`, `workbook-routing.md`, and playbook paths.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, `omp-plugin/registry/tools.json`, and `<​pack>/skills/<​skill>/SKILL.md` frontmatter under the repo root, plus the `GSD_POTETO_SUPERPOWERS` environment variable.
- `omp-plugin/scripts/sync_ledger.py` imports no transport module; it calls an injected client with `lookup`, `create`, and `update`, dynamically loads `integration_gate.py` beside itself for `validate_sync_map`, and reads `<​root>/.planning/run-ledger/sync-map.json` and state under `<​root>/.gsd/_sync/`. The `--client` file is loaded only after the live gate passes in `main`.
- `omp-plugin/scripts/teamkit_gates.py` consumes only caller-supplied JSON (`changed_files`, `ci_status`, `done_predicate`); `omp-plugin/scripts/thermo_slots.py` inventories paths under `--repo` without reading file contents and hashes the canonical request with SHA-256.

## Review notes

- Keep `_ENTRIES`/`ENTRIES`, `PRIORITY`, pattern weights, `CONFIDENCE_THRESHOLD`, and self-test cases in sync between `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts`; note the intentional divergence that only the Python file has `route_with_selection`, `--explain`, and `--log`.
- Preserve the anchored lookahead-chain pattern form in multi-cue regexes and the `cue_head` boundary rule; check bare-name handling stays literal-hyphen, case-insensitive, and full-text.
- For selection-log changes, verify field order, v1 normalisation in `read_selection_log`, and timestamp handling in `_at_from_ts` (booleans rejected, numeric timestamps converted, strings passed through).
- For ledger changes, test symlink and escape refusal in `_state_dir`, flock and single-write append in `_append`, `reconcile` lookup-before-create ordering, and that payloads themselves are never persisted (only hashes).
- For overlay changes, exercise audience filtering, duplicate detection, and iron-law verbatim checks in `check`; for gate and slot changes, verify fail-closed paths, sorted deterministic output, and exit-code mapping.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
- `omp-plugin/scripts/thermo_slots.py`
