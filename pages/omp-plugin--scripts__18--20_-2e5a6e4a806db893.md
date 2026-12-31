<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/20)","sourcesHash":"4287c91636579fb3acdc7252ac59813f83993c8f3814a118fdf45898e5917e32","sourceSha":"98373bf26cb65e0858572b3e96e4ff5752a9286c","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py"]} -->
# omp-plugin/scripts (18/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides deterministic command-line routing, overlay, synchronisation, and static-gate utilities for the `gsd-poteto` suite under `omp-plugin/scripts`.

## Interface

- `omp-plugin/scripts/suite_route.py` exports `ENTRY_KEYS`, `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `SELECTION_LOG_KEYS`, `self_test`, and `main`; its CLI accepts task text, `--shape`, `--json`, `--self-test`, `--explain`, and `--log`.
- `omp-plugin/scripts/suite_route.ts` is a standalone Node script with internal `cueHead`, `scoreEntry`, `route`, `selfTest`, and `main`; its CLI accepts task text, `--shape`, `--json`, `--self-test`, and `--help`, with no `--explain` or `--log`.
- `omp-plugin/scripts/superpowers_overlay.py` exports `OverlayError`, `validate_shape`, `load`, `skills_for`, `has_marker`, `render`, `check`, and `flow`; its CLI provides `check`, `resolve`, `render`, `flow`, and `--self-test`.
- `omp-plugin/scripts/sync_ledger.py` exports `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`, `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, `status_report`, and `main`; its CLI provides `status`, `plan`, `apply`, and `--self-test`.
- `omp-plugin/scripts/teamkit_gates.py` exports `evaluate` and `main`; its CLI reads `--input` or stdin, accepts `--json`, and provides `--self-test`.

## Contracts

- Both suite routers score weighted case-insensitive patterns from a 34-entry table, add weight `5` for a bare entry name found in the full text, score other cues only over `cue_head` (at most `4096` characters, truncated at a preceding space or newline), use `CONFIDENCE_THRESHOLD = 2`, and break score ties by the fixed `PRIORITY` list; below threshold they return `fallback`.
- `route_with_selection` in `omp-plugin/scripts/suite_route.py` raises `TypeError` for non-string input, returns mode `explicit` for the earliest bare name (priority breaks same-position ties), `ambiguous` with `entry: None` for a tied top score at or above threshold, `fallback` below threshold, otherwise `autonomous`; `route` instead auto-picks the priority winner on ties.
- `append_selection_log` raises `TypeError` for a non-dict record or non-dict `scores`/`rivals` items, writes one JSON line with the 15 `SELECTION_LOG_KEYS` in order and `schema_version: 2`, creates parent directories, and derives `at` from numeric, string, or invalid `ts` via `_at_from_ts`; `read_selection_log` skips blank lines, normalises missing fields, preserves unknown keys after canonical keys, and raises `ValueError` naming the 1-based line for malformed JSON or a non-object line.
- CLI exit codes in both routers are `0` for a non-`fallback` entry, `1` for `fallback`, and `2` for usage errors; `suite_route.py` `--explain` also returns `1` when the selection entry is `None` or `fallback`, and rejects combined `--explain`/`--shape`/task-text arguments.
- `validate_shape` in `omp-plugin/scripts/superpowers_overlay.py` enforces `schema_version == 1`, boolean `enabled`, kebab-case `pack` and skill names, non-empty `precedence`, skill rows with audience `worker` or `orchestrator`, null or single-line `iron_law`, 1–6 single-line directives of at most 300 characters, no skill in both `skills` and `excluded`, no duplicate references, worker-only `always`/`attach` references, and unique `flow` steps; `load` raises `OverlayError` on unreadable or invalid registry data, returns `(None, [])` for a missing file, disabled registry, or off-valued `GSD_POTETO_SUPERPOWERS`, returns `(None, warnings)` for a missing pack directory, and drops skills whose `SKILL.md` file is absent from `always`, `attach`, and `flow`.
- `sync_ledger.py` requires sync keys of three colon-separated parts matching `^[a-z0-9][a-z0-9_-]{0,40}$`, rejects null bytes, and raises `SyncError` for invalid keys, non-JSON payloads, malformed or duplicate items, and corrupt ledger records; ledger records must have kind `intent`, `confirm`, or `abandon`, integer non-boolean `seq`, and kind-specific valid `op`/`payload_hash`, `remote_id`, or `reason`.
- `plan_sync` maps an untouched key to `create`, a pending intent or missing `remote_id` to `reconcile`, an unchanged confirmed hash to `noop`, and any other confirmed key to `update`; `apply_sync` performs no client calls or writes in dry-run mode, refuses a non-dry-run apply with reason `projection_only` and exit `1` when `live_gate` fails, retries `RateLimited` up to `max_tries` with capped exponential backoff, degrades on `AuthError` with exit `3` and `gaps.jsonl` entries for remaining non-`noop` actions, and fails with exit `1` on exhausted retries or client errors.
- `evaluate` in `omp-plugin/scripts/teamkit_gates.py` raises `ValueError` unless the payload is an object and `changed_files` is a list of `{path, text}` string objects; it always returns deduplicated findings sorted by `(file, line, id, summary)` with keys `id`, `severity`, `file`, `summary`, plus gates `deslop`, `compiler`, and `verify_this`, where `deslop` findings are `warn` severity and only `compiler` or `verify_this` failure makes `main` return `1` (invalid input returns `2`).

## Connections

- `omp-plugin/scripts/suite_route.py` uses only the Python standard library (`argparse`, `json`, `re`, `sys`, `time`, `datetime`, `pathlib`, `typing`) and reads no table file at runtime; the entry table, priority, and thresholds are literals in the file.
- `omp-plugin/scripts/suite_route.ts` uses Node globals `console` and `process`, constructs `RegExp` objects from its literal table, and has no imports.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, compares the pack directory `<​pack>/skills/<​skill>/SKILL.md` in `check` and `render`, and reads `omp-plugin/registry/tools.json` in `check`; the default repo root is two directories above the script.
- `omp-plugin/scripts/sync_ledger.py` stores state under `<​root>/.gsd/_sync/ledger.jsonl` and `gaps.jsonl`, refuses symlinked state paths and resolved paths outside the root, dynamically loads the sibling `integration_gate.py` for `live_gate`, reads `<​root>/.planning/run-ledger/sync-map.json`, and loads a `--client` module only after the live gate passes in `main`.
- `omp-plugin/scripts/teamkit_gates.py` operates only on the caller-supplied JSON payload; `subprocess`, `tempfile`, and `sys.executable` are used only inside its self-test.

## Review notes

- Check parity between `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts` on every entry's `shape`, `workbook`, `done_check`, pattern, weight, `PRIORITY` order, threshold, and bare-name handling; the Python file additionally has `route_with_selection` and log writing that the TypeScript file lacks.
- Check changes to anchored patterns beginning with `^`: both routers compile those with multiline semantics while other patterns are not multiline, and several patterns use repeated lookahead-and-backreference chains rather than plain `.*` sequences.
- Check `cue_head`/`cueHead` truncation and the exception that bare-name patterns search the full text while all other patterns search only the head.
- Check `superpowers_overlay.py` for divergence between `validate_shape` (structural only), `load` (drops missing skill files and rewrites `always`/`attach`/`flow`), and `check` (also compares pack contents, frontmatter names, verbatim `iron_law` text, and registry tool names).
- Check `sync_ledger.py` append paths: `_append` rescans the ledger under `flock` to assign `seq`, `_run_live` replans under `_ApplyLock` before executing, and `_execute` writes `intent` before each client `create`/`update` and `confirm` after it.
- Check `teamkit_gates.py` CI traversal: a dict node returns on the first present `conclusion`, `bucket`, or `result` value, then `failed`/`success` booleans, then `state`/`status`, before recursing into named child keys and remaining dict/list values; comment extraction treats `//`, `#`, `/*`, and `--` as comment starts with special cases for `:` before `//` and non-space before `--`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
