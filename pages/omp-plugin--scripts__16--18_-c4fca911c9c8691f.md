<!-- openwiki:v1 {"module":"omp-plugin/scripts (16/18)","sourcesHash":"4287c91636579fb3acdc7252ac59813f83993c8f3814a118fdf45898e5917e32","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py"]} -->
# omp-plugin/scripts (16/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic task-to-suite routing and standalone support tools for overlay validation, tracker-sync planning, and static quality gates.

## Interface

- `omp-plugin/scripts/suite_route.py` exports `ENTRY_KEYS`, `PRIORITY`, `CONFIDENCE_THRESHOLD`, `MAX_CUE_CHARS`, `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `self_test`, and `main`. Its CLI accepts task text, `--shape`, `--json`, `--explain`, `--log`, and `--self-test`; callers use `route` for a single result and `route_with_selection` for mode, rationale, top-three scores, candidates, and ledger writing.
- `omp-plugin/scripts/suite_route.ts` provides `cueHead`, `scoreEntry`, `route`, `selfTest`, and `main` as a script entry point. Its CLI accepts task text, `--shape`, `--json`, `--self-test`, and `--help`; it does not implement `--explain`, `--log`, or `route_with_selection`.
- `omp-plugin/scripts/superpowers_overlay.py` exports `OverlayError`, `overlay_path`, `pack_skills_dir`, `skill_rel`, `validate_shape`, `load`, `skills_for`, `has_marker`, `render`, `check`, and `flow`, with `check`, `resolve`, `render`, and `flow` subcommands.
- `omp-plugin/scripts/sync_ledger.py` exports `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`, the `SyncClient` protocol, `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, `status_report`, and `main`, with `status`, `plan`, and `apply` subcommands.
- `omp-plugin/scripts/teamkit_gates.py` exports `evaluate` and `main`; its CLI reads JSON from `--input` or stdin and supports `--json` and `--self-test`.

## Contracts

- Both routers score case-insensitive weighted patterns, break equal scores by `PRIORITY`, and return `fallback` when the best score is below `CONFIDENCE_THRESHOLD` (`2`). Cue patterns see only `cue_head` text bounded by `MAX_CUE_CHARS` (`4096`), trimmed to a preceding space or newline when the bound cuts a word; bare entry-name patterns search the full text with weight `5`.
- In `omp-plugin/scripts/suite_route.py`, `route_with_selection` raises `TypeError` for non-string input. A bare entry name produces `explicit`; a tied top score at or above threshold produces `ambiguous` with `entry=None`; a clear winner produces `autonomous`; otherwise it produces `fallback`. `route` instead resolves ties by priority. Router exit codes are `0` for a selected entry, `1` for fallback or no confident match, and `2` for usage errors.
- `append_selection_log` requires a dict and dict score/rival entries, derives `workbook` from the entry table when absent, emits the 15-key `SELECTION_LOG_KEYS` record with `schema_version=2`, creates parent directories, and appends one JSON line. `read_selection_log` skips blank lines, preserves unknown keys after canonical keys, and raises `ValueError` naming the 1-based line for malformed or non-object lines.
- `omp-plugin/scripts/superpowers_overlay.py` validates registry shape in `validate_shape`, including `schema_version=1`, boolean `enabled`, kebab-case names, one-line iron laws, directive count/length limits, duplicate references, unknown skills, and worker-audience restrictions for `always` and `attach`. `load` returns `None` for a missing registry, disabled overlay, or missing pack directory; drops missing skills with warnings; and raises `OverlayError` for unreadable or structurally invalid registries. `check` reports unclassified pack skills, missing declared skills, frontmatter-name mismatches, iron laws not present verbatim, and tools absent from the registry.
- `omp-plugin/scripts/sync_ledger.py` requires sync keys as three colon-separated parts matching `^[a-z0-9][a-z0-9_-]{0,40}$`. `normalize_items` requires exactly `key` and `payload`, dictionary payloads, canonical JSON, and unique keys. Ledger records require known kinds, integer non-boolean `seq`, valid keys, and kind-specific fields; malformed ledger data raises `SyncError`. `plan_sync` is order-preserving and emits `create`, `update`, `noop`, or `reconcile`. `apply_sync` is dry-run by default; live application requires `live_gate` to find a valid sync map with non-null `h4_resume`, otherwise it returns refusal with `projection_only`. `_ApplyLock` rejects concurrent applies with `apply_locked`.
- `omp-plugin/scripts/teamkit_gates.py` requires the input to be a JSON object and `changed_files` entries to have string `path` and `text`. Comment markers and commented-out-code heuristics produce warn-only deslop findings; CI failure text produces `compiler/ci-failure`; a missing or blank `done_predicate` produces `verify-this/missing-done-predicate`. Output findings are sorted and deduplicated. Exit is `1` when `compiler` or `verify_this` fails, `0` otherwise, and `2` for invalid input.

## Connections

- `omp-plugin/scripts/suite_route.py` depends only on the Python standard library and on its in-code entry table; `append_selection_log` writes to a caller-supplied path. `omp-plugin/scripts/suite_route.ts` uses Node type-stripping with no package dependency shown.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, `omp-plugin/registry/tools.json`, and `SKILL.md` files under `<​repo>/<​pack>/skills/`. The disable path reads `GSD_POTETO_SUPERPOWERS` from the supplied environment mapping or `os.environ`.
- `omp-plugin/scripts/sync_ledger.py` stores state under `<​root>/.gsd/_sync/`, reads `<​root>/.planning/run-ledger/sync-map.json`, dynamically loads the sibling `integration_gate.py` for `validate_sync_map`, and dynamically loads a caller-supplied client file only for live apply. Tracker access is through the injected `SyncClient` methods `lookup`, `create`, and `update`.
- `omp-plugin/scripts/teamkit_gates.py` consumes only caller-supplied JSON; its subprocess use is confined to `_self_test`.

## Review notes

- When changing routing, check both router implementations for entry order, pattern weights, `PRIORITY`, threshold behaviour, cue-truncation behaviour, bare-name matching, and the shared self-test cases; also check the multi-cue `^(?=(...))` patterns rather than replacing them with chained `.*` forms.
- When changing selection records, check `SELECTION_LOG_KEYS`, timestamp derivation in `_at_from_ts`, handling of boolean versus numeric timestamps, legacy log normalisation, and exit-code differences between `--explain`, task, and `--shape` paths.
- When changing the overlay, check audience enforcement, excluded-versus-declared classification, missing-skill pruning from `always`, `attach`, and `flow`, and whether registry or pack absence should warn, return `None`, or raise.
- When changing sync, check symlink and path-escape rejection in `_state_dir`, flock and sequence assignment in `_append`, re-planning under `_ApplyLock`, reconcile handling in `_execute`, retry bounds for `RateLimited`, and gap/exit-code handling for `AuthError`.
- When changing teamkit gates, check comment extraction across line and block comments, CI payload traversal order, deduplication, deterministic ordering, and that deslop findings remain warn-only for exit status.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
