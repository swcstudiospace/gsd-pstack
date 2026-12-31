<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/21)","sourcesHash":"dc97e4111b95b4db4b8bb05945830cd603fb5de015114c18f54b5d163c9bcf6f","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py","omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py"]} -->
# omp-plugin/scripts (18/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

These scripts provide opt-in Substrate audit hooks, deterministic suite routing, a Superpowers overlay, and a projection-first tracker-sync ledger.

## Interface

- `omp-plugin/scripts/substrate_replay.py`: `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam(point, root, environ, client)`; CLI only supports `--self-test`, otherwise usage and exit 2.
- `omp-plugin/scripts/substrate_subgraph.py`: `enabled`, `subgraph_name`, `graph_id`, `compose(client, name, graph, repo)`, and `check_seam(point, environ, client)`; CLI only supports `--self-test`.
- `omp-plugin/scripts/substrate_verdicts.py`: `enabled`, `shortfall`, `finding_args`, and `record_run(result, repo, pr, head_sha, environ, client)`; CLI only supports `--self-test`.
- `omp-plugin/scripts/suite_route.py`: `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `self_test`, and CLI routing by task text, `--shape`, `--explain`, `--json`, and `--log`.
- `omp-plugin/scripts/suite_route.ts`: `cueHead`, `scoreEntry`, `route`, `selfTest`, and CLI routing by task text or `--shape`, with `--json`; it has no selection-log or `--explain` equivalent in the shown source.
- `omp-plugin/scripts/superpowers_overlay.py`: `OverlayError`, `validate_shape`, `load`, `skills_for`, `render`, `check`, `flow`, `has_marker`, plus `check`/`resolve`/`render`/`flow` subcommands and `--self-test`.
- `omp-plugin/scripts/sync_ledger.py`: `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, `status_report`, and `status`/`plan`/`apply` subcommands.

## Contracts

- Substrate seams are off unless the relevant env var, trimmed and lowercased, equals `on`; when off, `audit_seam` and `check_seam` return `None` and `record_run` returns `{"status": "off"}` before constructing a client.
- In `omp-plugin/scripts/substrate_replay.py`, `compare` returns `baseline` without stored string digest, `match` on equal digest, `advanced` only when stored steps are an int and current steps are greater, otherwise `drift`; drift and match return the stored dict. `replay_digest` returns `unavailable` for a non-ok answer or missing/empty digest, coerces non-int `total_steps` to 0, `clean` only for literal `True`, and findings to a list length or 0. `load_store` returns `{}` on `OSError`/`ValueError`; `save_store` swallows `OSError`.
- In `omp-plugin/scripts/substrate_subgraph.py`, `compose` returns `composed` with reply `nodes`/`edges` on ok, `exists` when a failed reason contains `exists`, else `unavailable`; missing name takes precedence over missing graph in the `unbound` reason.
- In `omp-plugin/scripts/substrate_verdicts.py`, `shortfall` emits only `missing:`, `unchecked:`, `checks:not-green`, and `head:not-live` identifiers. Finding refs are repo/PR plus a 12-char SHA-256 of sorted lacks, sanitized and capped. `record_run` returns `no-pr` without repo or PR, records a finding only when lacks are non-empty, then traces, records fix nodes for open findings whose lacks are not all still present, and records rereview nodes split by whether recorded lacks intersect the current shortfall; at `SUMMARY_MAX`, `_lacks_of` discards the last parsed lack.
- In both suite routers, cue scoring uses at most 4096 chars trimmed to a word boundary, while bare entry names search the full text and add 5; `CONFIDENCE_THRESHOLD` is 2 and ties break by `PRIORITY`. Python `route_with_selection` additionally returns `explicit`, `ambiguous` with no picked entry, `autonomous`, or `fallback`.
- `omp-plugin/scripts/superpowers_overlay.py` enforces schema version 1, boolean `enabled`, kebab-case names, worker/orchestrator audiences, 1–6 one-line directives of at most 300 chars, non-empty precedence/flow, and no skill in both `skills` and `excluded`. `load` returns `None` for a missing file, disabled overlay, or missing pack directory, raises `OverlayError` for unreadable or invalid registries, and drops skills whose files are missing.
- `omp-plugin/scripts/sync_ledger.py` requires sync keys as three `^[a-z0-9][a-z0-9_-]{0,40}$` parts, hashes canonical JSON payloads, validates ledger records by kind, rejects non-newline-terminated or malformed ledgers, symlinked state paths, and duplicates in desired items. `apply_sync` is dry-run by default; live mode is refused as `projection_only` unless the live gate passes, replans under an apply lock, retries `RateLimited` up to 4 tries with capped backoff, and degrades with exit code 3 on `AuthError`.

## Connections

- The three Substrate modules insert their script directory into `sys.path` and import `substrate_client`; they read `GSD_SUBSTRATE_*` and `GSD_SUBSTRATE_GRAPH_ID` from the supplied environ mapping or `os.environ`, and construct `substrate_client.SubstrateClient.from_env` only when no client is injected.
- `omp-plugin/scripts/substrate_replay.py` persists per-graph baselines under `.gsd/substrate-replay.json` below the supplied root and calls `loop_replay` with `limit: 200`.
- `omp-plugin/scripts/suite_route.py` writes selection records to a caller-supplied JSONL path and normalizes v1/v2 lines on read; neither router reads the workbook documents named in its entry strings.
- `omp-plugin/scripts/superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, `omp-plugin/registry/tools.json`, and `<​pack>/skills/<​skill>/SKILL.md` files below the repo root, and renders frontmatter descriptions from those files.
- `omp-plugin/scripts/sync_ledger.py` imports no transport module; it uses an injected client with `lookup`/`create`/`update`, loads a sibling `integration_gate.py` for sync-map validation, reads `.planning/run-ledger/sync-map.json`, and writes only under `.gsd/_sync/`.

## Review notes

- Check env-gating and unbound ordering first: any non-`on` value must make no Substrate call, and replay must not touch its store file when off.
- For replay changes, verify baseline movement per verdict, truncated digest display, and that store-write failures remain swallowed.
- For verdict changes, exercise short, clean, previously-open, previously-fixed, unavailable-trace, and bad-head-SHA runs; stable refs and summary-derived lacks drive closure.
- For router changes, keep the Python and TypeScript entry tables, priorities, bare-name handling, cue-head bound, threshold, and shared self-test cases aligned, and account for Python-only selection modes.
- For overlay changes, test malformed registries, disabled/missing-pack degradation, missing-skill pruning, audience checks, verbatim iron-law checks, and registry-tool references.
- For sync changes, test dry-run silence, live-gate refusal, reconcile-after-intent, noop/update planning, lock contention, rate-limit exhaustion, and auth degradation with gap records.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/substrate_replay.py`
- `omp-plugin/scripts/substrate_subgraph.py`
- `omp-plugin/scripts/substrate_verdicts.py`
- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
