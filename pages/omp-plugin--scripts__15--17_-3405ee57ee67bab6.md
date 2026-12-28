<!-- openwiki:v1 {"module":"omp-plugin/scripts (15/17)","sourcesHash":"4287c91636579fb3acdc7252ac59813f83993c8f3814a118fdf45898e5917e32","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py","omp-plugin/scripts/teamkit_gates.py"]} -->
# omp-plugin/scripts (15/17)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts in `omp-plugin/scripts` route tasks to suite entries, attach Superpowers discipline to tools, project tracker state through a local ledger, and evaluate static teamkit gates.

## Interface

- `omp-plugin/scripts/suite_route.py`: CLI (`main`, exit 0 selected / 1 fallback / 2 usage) plus `route`, `route_with_selection`, `score_entry`, `entry_hits`, `cue_head`, `append_selection_log`, `read_selection_log`, `self_test`. `main` handles task text, `--shape`, `--explain`, `--json`, `--log`, `--self-test`; `--explain`/`--shape`/task are mutually exclusive.
- `omp-plugin/scripts/suite_route.ts`: Node CLI with internal `route`, `scoreEntry`, `cueHead`, `selfTest`, `main`; supports task text, `--shape`, `--json`, `--self-test`, `--help`, but no `--explain` or `--log`.
- `omp-plugin/scripts/superpowers_overlay.py`: `validate_shape`, `load`, `skills_for`, `render`, `check`, `flow`, `has_marker`, `overlay_path`, `pack_skills_dir`, `skill_rel`; CLI subcommands `check`, `resolve`, `render`, `flow`, plus `--self-test`. `OverlayError` signals malformed overlay.
- `omp-plugin/scripts/sync_ledger.py`: `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, `status_report`; CLI `status`/`plan`/`apply`/`--self-test`. Injected clients implement `SyncClient.lookup/create/update`; exceptions are `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`.
- `omp-plugin/scripts/teamkit_gates.py`: `evaluate(payload)` and CLI `main` (`--input`, `--json`, `--self-test`).

## Contracts

- Both routers sum weights of matched patterns per entry, add 5 for a literal bare entry name (hyphen does not match space/`_`), sort by score descending then `PRIORITY`, and return `fallback` below `CONFIDENCE_THRESHOLD = 2`. Cue patterns see only `cue_head`: 4096 chars, truncated at last space/newline unless the next char is space/newline; bare names search full text. In Python, `route_with_selection` gives explicit earliest bare name priority, returns `entry: None` with `candidates` on top-score ties at/above threshold, and raises `TypeError` for non-string input. `append_selection_log` writes one JSONL line in `SELECTION_LOG_KEYS` order with `schema_version: 2`, creates parent dirs, and raises `TypeError` for non-dict records/scores/rivals. `read_selection_log` normalises v1 lines, preserves unknown keys after canonical keys, skips blanks, and raises line-numbered `ValueError` on malformed or non-object lines.
- `omp-plugin/scripts/superpowers_overlay.py`: `validate_shape` requires `schema_version: 1`, boolean `enabled`, kebab-case `pack`, non-empty `precedence`, non-empty `skills`, 1–6 one-line directives ≤300 chars, no skill both included and excluded, worker-only skills in `always`/`attach`, and unique `flow` steps. `load` returns `(None, [])` for missing registry or disabled/off state, `(None, [warning])` for missing pack dir, drops missing skills with warnings, and raises `OverlayError` on unreadable or invalid registry. `check` additionally flags unclassified pack skills, missing declared skills, frontmatter-name mismatch, iron laws not verbatim in the pack file, and attach/flow tools absent from the tool registry. Exit is 0, 1 on check findings, 2 on usage/malformed.
- `omp-plugin/scripts/sync_ledger.py`: keys are three colon parts matching `^[a-z0-9][a-z0-9_-]{0,40}$`; payloads are hashed as sha256 of canonical JSON (sorted keys, `allow_nan=False`). Ledger records are validated as `intent`/`confirm`/`abandon`; corrupt JSON, bad hashes/ids, missing trailing newline, symlinked state paths, or escapes raise `SyncError("ledger_corrupt")` or path errors. `plan_sync` yields `create`/`update`/`noop`/`reconcile` per item in input order. `apply_sync` is dry-run by default (no client calls, no writes); live mode requires `live_gate` (valid sync-map via sibling `integration_gate.py` with non-null `h4_resume`) else `projection_only` exit 1. Under a non-blocking apply lock it re-plans, writes intent before remote calls, retries `RateLimited` up to 4 tries with capped exponential backoff, degrades on `AuthError` with a gap line and exit 3, and halts remaining work on failure.
- `omp-plugin/scripts/teamkit_gates.py`: `evaluate` raises `ValueError` unless input is an object with `changed_files` as `{path, text}` pairs. Deslop findings (TODO/FIXME/HACK/XXX markers, commented-out code) are `warn` only and fail only `gates.deslop`. Missing/blank `done_predicate` fails `verify_this`; failure words in CI `conclusion`/`bucket`/`result`/`failed`/`success`/`state`/`status` (recursing into jobs/checks/steps/rollups) fail `compiler`. Findings are sorted by `(file, line, id, summary)` and deduplicated. Exit 1 only for compiler/verify failure, 2 for invalid input.

## Connections

- `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts` share the entry table (`entry`/`shape`/`workbook`/`done_check`/`patterns`), `PRIORITY`, threshold, and self-test cases; both output `workbook` and `done_check` strings but do not execute them. Python uses stdlib `re`/`argparse`/`json`; the TS file has no imports and relies on Node type-stripping.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, `omp-plugin/registry/tools.json`, and `<​pack>/skills/<​skill>/SKILL.md` under the repo; `GSD_POTETO_SUPERPOWERS` values `0/off/false/no` disable it. `_repo` defaults to two parents above the script.
- `omp-plugin/scripts/sync_ledger.py` imports no transport module; it writes only `<​root>/.gsd/_sync/ledger.jsonl` and `gaps.jsonl` under `flock`, reads `<​root>/.planning/run-ledger/sync-map.json` read-only, dynamically loads sibling `integration_gate.py`, and loads a `--client` file's `make_client()` only after the live gate passes.
- `omp-plugin/scripts/teamkit_gates.py` consumes caller-supplied JSON only; `subprocess`/`tempfile` appear only in its self-test.

## Review notes

- Router changes must keep the Python and TS entry tables, pattern weights, `PRIORITY`, threshold, and 4096-char cue bound in sync; preserve the atomic-lookahead `^(?=(.*?A))\1...` chain form and the `MULTILINE`/`m`-flag-only-for-`^` compilation. Check explicit-name, tie, and fallback paths in both `route` variants and the differing watch/land self-test phrasings.
- Selection-log changes must keep canonical key order, `ts`/`at` derivation (bool yields no `at`), and v1 normalisation in `read_selection_log`.
- Overlay changes: test audience filtering (`skills_for` returns attach-then-always, deduplicated, worker only via validation), missing-skill pruning across `always`/`attach`/`flow`, and `render` frontmatter/`Use when:` extraction.
- Ledger changes: verify intent-before-create ordering, reconcile lookup-before-create, seq assignment under lock, and that no payload text is persisted (only hashes and ids).
- Gates changes: verify comment-token scanning (`//` after `:`, `--` after non-space, block comments), CI node precedence (first of conclusion/bucket/result short-circuits), and that deslop warnings never change the exit code.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
- `omp-plugin/scripts/teamkit_gates.py`
