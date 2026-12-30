<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/19)","sourcesHash":"4287c91636579fb3acdc7252ac59813f83993c8f3814a118fdf45898e5917e32","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py"]} -->
# omp-plugin/scripts (17/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase routes task text to suite entries, layers Superpowers skills onto tools, synchronises tracker state through an append-only ledger, and evaluates static teamkit gates over supplied input.

## Interface

`omp-plugin/scripts/suite_route.py` exports `route`, `route_with_selection`, `score_entry`, `entry_hits`, `cue_head`, `append_selection_log`, `read_selection_log`, `ENTRY_KEYS`, `SELECTION_LOG_KEYS`, and `CONFIDENCE_THRESHOLD`; its CLI accepts task text, `--shape`, `--explain`, `--json`, `--log`, and `--self-test`, called by `main`. `omp-plugin/scripts/suite_route.ts` is a script-only twin exporting nothing; `route`, `scoreEntry`, and `cueHead` are internal and `main(process.argv.slice(2))` handles task text, `--shape`, `--json`, `--self-test`, and `--help`. It has no `--explain`, `--log`, or selection-record mode.

`omp-plugin/scripts/superpowers_overlay.py` exports `OverlayError`, `validate_shape`, `load`, `skills_for`, `render`, `check`, `flow`, `has_marker`, `overlay_path`, `pack_skills_dir`, and `skill_rel`; CLI subcommands are `check`, `resolve`, `render`, and `flow`.

`omp-plugin/scripts/sync_ledger.py` exports `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, `status_report`, and exception types; clients implement the `SyncClient` protocol with `lookup`, `create`, and `update`. CLI subcommands are `status`, `plan`, and `apply`.

`omp-plugin/scripts/teamkit_gates.py` exports `evaluate`; `main` reads JSON from `--input` or stdin and supports `--json` and `--self-test`.

## Contracts

Suite routing sums weighted case-insensitive regex matches per entry, searches bare entry names with weight 5 over full text, and searches other cues only over `cue_head` text, capped at 4096 characters and trimmed to a preceding space or newline when cut mid-word. `route` picks the highest score, breaking ties by `PRIORITY`, and returns `fallback` when the best score is below 2. `route_with_selection` gives explicit bare names precedence by earliest position then priority, returns `ambiguous` with `entry: None` for tied top scores at or above threshold, and never auto-picks ties; non-string input raises `TypeError`. Entry tables hold `entry`, `shape`, `workbook`, `done_check`, and `patterns` for 35 entries including `fallback` with no patterns. Exit codes are 0 for a selected entry, 1 for fallback, and 2 for usage errors, except `--explain` in `omp-plugin/scripts/suite_route.py` returns 0 only when its entry is neither null nor `fallback`.

`append_selection_log` requires a dict, normalises `scores` and `rivals` entries, writes one JSON line in `SELECTION_LOG_KEYS` order with `schema_version: 2`, creates parent directories, and accepts `now` as a value or callable. `read_selection_log` skips blank lines, preserves unknown keys after canonical keys, and raises `ValueError` naming the 1-based line number for malformed or non-object lines.

In `omp-plugin/scripts/superpowers_overlay.py`, `validate_shape` requires `schema_version` integer 1, boolean `enabled`, kebab-case `pack`, non-empty string `precedence`, non-empty `skills`, each skill audience in `worker`/`orchestrator`, `iron_law` null or one line, and 1–6 one-line directives of at most 300 chars; `always` and `attach` may reference only known `worker` skills, `flow` steps must be unique, and no skill may appear in both `skills` and `excluded`. `load` returns `(None, [])` for a missing registry, disabled registry, or off-switch environment value, returns `(None, warnings)` when the pack directory is absent, drops skills whose `SKILL.md` file is missing with warnings, and raises `OverlayError` for unreadable or malformed registry data. `check` reports missing, undeclared, or unclassified pack skills, frontmatter name mismatches, `iron_law` text not found verbatim, and `attach`/`flow` tools absent from the tool registry.

In `omp-plugin/scripts/sync_ledger.py`, keys must be three colon-separated parts matching `^[a-z0-9][a-z0-9_-]{0,40}$`; payloads must be JSON-serialisable with `allow_nan=False` and are hashed as sha256 of canonical JSON. Ledger records are validated by kind, integer `seq`; corrupt or unterminated ledgers raise `SyncError`. State paths refuse symlinks and escapes outside the root. `_append` uses `flock`, `O_APPEND|O_NOFOLLOW`, mode `0o600`, and assigns `seq` as max existing plus one when requested. `plan_sync` yields `create`, `update`, `noop`, or `reconcile` per item. `apply_sync` is dry-run by default with no client calls or writes; a live run requires `live_gate` to find a valid sync-map with non-null `h4_resume`, otherwise returns `projection_only`. `_run_live` re-plans under a non-blocking apply lock; `RateLimited` is retried up to `MAX_TRIES` with backoff capped at 8.0 seconds, `AuthError` writes gap records and degrades with exit 3, and other client exceptions are reported by type name only.

In `omp-plugin/scripts/teamkit_gates.py`, `evaluate` raises `ValueError` unless the payload is an object whose `changed_files` is a list of `{path, text}` string objects. Findings are sorted by `(file, line, id, summary)` and deduplicated. Deslop findings are `warn` only; `compiler` is false when `ci_status` contains failure-indicating text; `verify_this` is false when `done_predicate` is missing or blank. `main` exits 1 when `compiler` or `verify_this` fails, 0 otherwise, and 2 on I/O or JSON errors.

## Connections

`omp-plugin/scripts/suite_route.py` uses only the Python standard library. `omp-plugin/scripts/suite_route.ts` uses no imports and runs as a Node script. `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, `omp-plugin/registry/tools.json`, and `<​pack>/skills/<​skill>/SKILL.md` files, and reads the `GSD_POTETO_SUPERPOWERS` environment variable. `omp-plugin/scripts/sync_ledger.py` reads `<​root>/.planning/run-ledger/sync-map.json`, dynamically loads `integration_gate.py` beside itself for `validate_sync_map`, loads an optional client module defining `make_client()`, and writes under `<​root>/.gsd/_sync/`. `omp-plugin/scripts/teamkit_gates.py` operates on caller-supplied JSON; `subprocess` and `tempfile` are used only by its self-test.

## Review notes

Check that any entry, pattern, weight, or priority change is mirrored between `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts`, including lookahead chain patterns, the `watch-pr` self-test text difference, threshold, and cue truncation. For routing changes, verify explicit-name precedence, ambiguous ties, fallback scoring, and `--log` interaction with `--shape`, `--explain`, and task modes. For `omp-plugin/scripts/superpowers_overlay.py`, verify audience filtering in `always`/`attach`, dropping of missing skills from all four collections, and `check` coverage of pack contents. For `omp-plugin/scripts/sync_ledger.py`, verify reconcile behaviour after intent without confirm, re-planning under lock, symlink handling, sequence assignment, and retry or auth halting. For `omp-plugin/scripts/teamkit_gates.py`, verify comment extraction across line and block comments, CI failure traversal order, and that deslop warnings alone do not change the exit code.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
