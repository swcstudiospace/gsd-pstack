<!-- openwiki:v1 {"module":"omp-plugin/scripts (17/20)","sourcesHash":"dc97e4111b95b4db4b8bb05945830cd603fb5de015114c18f54b5d163c9bcf6f","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py","omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts","omp-plugin/scripts/superpowers_overlay.py","omp-plugin/scripts/sync_ledger.py"]} -->
# omp-plugin/scripts (17/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` provides opt-in Substrate adapters, a deterministic suite router in Python and TypeScript, a Superpowers overlay validator/renderer, and an idempotent tracker-sync ledger.

## Interface

- `omp-plugin/scripts/substrate_replay.py`: `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam(point, root, environ=None, client=None)`; its CLI supports only `--self-test`, otherwise it prints usage and returns 2.
- `omp-plugin/scripts/substrate_subgraph.py`: `enabled`, `subgraph_name`, `graph_id`, `compose(client, name, graph, repo)`, and `check_seam(point, environ=None, client=None)`; its CLI likewise supports only `--self-test`.
- `omp-plugin/scripts/substrate_verdicts.py`: `enabled`, `shortfall(result)`, `finding_args(result, repo, pr, graph)`, and `record_run(result, repo=..., pr=..., head_sha=None, environ=None, client=None)`; its CLI supports only `--self-test`.
- `omp-plugin/scripts/suite_route.py`: `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, plus CLI task text, `--shape`, `--json`, `--explain`, `--log`, and `--self-test`; exit codes are 0 for a selected entry, 1 for fallback, and 2 for usage errors.
- `omp-plugin/scripts/suite_route.ts`: a non-module CLI exposing the same task/`--shape`/`--json`/`--self-test` routing surface through internal `route` and `scoreEntry`; it has no `--explain` or `--log`.
- `omp-plugin/scripts/superpowers_overlay.py`: `OverlayError`, `validate_shape`, `load`, `skills_for`, `has_marker`, `render`, `check`, and `flow`; CLI subcommands are `check`, `resolve`, `render`, and `flow`, with `--self-test` at top level.
- `omp-plugin/scripts/sync_ledger.py`: `SyncError`, `RateLimited`, `AuthError`, `RetriesExhausted`, the `SyncClient` protocol, `validate_key`, `canonical_json`, `payload_hash`, `normalize_items`, `ledger_state`, `plan_sync`, `public_action`, `read_ledger`, `append_intent`, `append_confirm`, `abandon`, `append_gap`, `live_gate`, `apply_sync`, and `status_report`; CLI subcommands are `status`, `plan`, and `apply`.

## Contracts

- The three Substrate adapters are enabled only when their environment flag trims and lowercases to exactly `on`; when disabled, the seam functions return `None` or `{"status": "off"}` without constructing a default client. Missing required names return an `unbound` result in `substrate_replay.py` and `substrate_subgraph.py`; `substrate_verdicts.py` returns `no-pr` when `repo` or `pr` is `None`.
- In `substrate_replay.py`, `compare` returns `baseline` for absent/invalid stored digests, `match` for equal digests, `advanced` only when the new digest differs and `total_steps` strictly exceeds a stored integer, and `drift` otherwise; only `baseline` and `advanced` replace the stored entry. `load_store` returns `{}` on `OSError`/`ValueError`, and `save_store` suppresses `OSError`.
- In `substrate_subgraph.py`, `compose` returns `composed` on `answer.ok`, `exists` when a failed answer's reason contains `exists`, and `unavailable` otherwise.
- In `substrate_verdicts.py`, `finding_args` returns `None` when `shortfall` is empty; otherwise its ref is built from a sanitized `review-gate-{repo}-{pr}-{sha256-prefix}` string truncated to 120 chars, and its summary is truncated to 200 chars. `record_run` records a finding when present, then traces the PR, records `fix` nodes for open findings whose parsed lacks are not all still present, and records grouped `rereview` nodes for awaiting or newly fixed findings according to whether their parsed lacks intersect the current shortfall; a summary at the 200-char cap has its last parsed lack dropped before satisfaction is judged.
- In both suite routers, cue scoring is limited to a 4096-character head cut at a word boundary, while bare entry names are searched in the full text and add weight 5; `CONFIDENCE_THRESHOLD` is 2. Python `route` breaks ties by `PRIORITY`, whereas `route_with_selection` prefers the earliest bare-name hit, returns `ambiguous` with `entry: None` on a tied top score at or above threshold, and `fallback` below threshold. TypeScript `suite_route.ts` has only the priority-tie-breaking `route` path.
- `superpowers_overlay.py` `validate_shape` enforces schema version 1, boolean `enabled`, kebab-case names, bounded one-line directives, worker-only `always`/`attach` references, and unique flow steps; `load` raises `OverlayError` for unreadable or shape-invalid registry data and drops skills whose `SKILL.md` file is absent.
- `sync_ledger.py` validates sync keys as three colon-separated parts matching its part regex, hashes payloads as SHA-256 of canonical JSON, and folds ledger records through `intent`/`confirm`/`abandon` states; `apply_sync` is dry-run by default and refuses live work when `live_gate` does not confirm a valid sync map with non-null `h4_resume`.

## Connections

- `substrate_replay.py`, `substrate_subgraph.py`, and `substrate_verdicts.py` import the sibling `substrate_client` module and call `client.degrade(...)` with tool names `loop_replay`, `subgraph_instantiate`, `verdict_record`, and `verdict_trace`; replay state is stored under `.gsd/substrate-replay.json` relative to a caller-supplied root.
- `suite_route.py` appends selection records to a caller-supplied JSONL path and normalizes legacy lines on read; `suite_route.ts` depends only on Node's runtime and mirrors the Python entry, pattern, priority, and threshold tables shown in the source.
- `superpowers_overlay.py` reads `omp-plugin/registry/superpowers.json`, skill files under `<​pack>/skills/<​skill>/SKILL.md`, and `omp-plugin/registry/tools.json`.
- `sync_ledger.py` writes only under `<​root>/.gsd/_sync/`, reads `<​root>/.planning/run-ledger/sync-map.json` for the live gate, dynamically loads the sibling `integration_gate.py`, and loads a caller-named client module only in the CLI live-apply path.

## Review notes

- When changing routing, check both `suite_route.py` and `suite_route.ts` for entry, pattern, `PRIORITY`, threshold, explicit-name, and cue-head parity, and preserve the atomic-lookahead pattern forms used for multi-cue matches.
- When changing replay or verdict logic, check baseline movement, step-count comparison, ref/summary truncation, and the parsed-lack discard at the summary cap, since those determine whether state advances or repeats.
- When changing `sync_ledger.py`, check the re-plan under the apply lock, the `reconcile` lookup-before-create path, bounded `RateLimited` retries, and gap recording on `AuthError`, because those paths govern duplicate creation and partial completion.
- When changing `superpowers_overlay.py`, check `validate_shape`, `check`, and the shipped registry together: `check` additionally requires every pack skill to be classified and every attached/flow tool to exist in the tool registry shown in the source.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/substrate_replay.py`
- `omp-plugin/scripts/substrate_subgraph.py`
- `omp-plugin/scripts/substrate_verdicts.py`
- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
- `omp-plugin/scripts/superpowers_overlay.py`
- `omp-plugin/scripts/sync_ledger.py`
