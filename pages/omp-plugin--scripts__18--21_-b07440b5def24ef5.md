<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/21)","sourcesHash":"133dca338a7abf4497048fd81f66b47c58b61725b42a3aac34405befe64bed95","sourceSha":"502a7581be5126627e113c8a7df34fd27d8b773d","sources":["omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py","omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts"]} -->
# omp-plugin/scripts (18/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides opt-in adapters from Core phase seams to Substrate services and a deterministic router that maps task text to suite entries.

## Interface

- `omp-plugin/scripts/substrate_health.py`: `enabled`, `graph_id`, `seam_check`, `check_seam`, and `halt_question`; `seam_check` calls `loop_health` and `loop_budget`, while `halt_question` builds a HITL question dict with scope `phase:<​key>`.
- `omp-plugin/scripts/substrate_phase_entry.py`: `enabled`, `graph_id`, `node_id`, `fetch_brief`, and `check_seam`; `fetch_brief` calls `phase_entry` and returns counts, `median_usd`, `risk`, and the first failure hit.
- `omp-plugin/scripts/substrate_precedent.py`: `mode`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, and `mirror_answer`; these call `gate_precedent`, `gate_precedent_record`, `htil_ask`, and `htil_answer`.
- `omp-plugin/scripts/substrate_programme.py`: `enabled`, `programme_id`, `fetch_summary`, and `check_seam` calling `programme_frontier`.
- `omp-plugin/scripts/substrate_receipt.py`: `enabled`, `capture`, and `report` in the portion shown; `capture` builds a `tool.receipt` payload and `_send` emits it via `events_emit`.
- `omp-plugin/scripts/substrate_replay.py`: `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, and `audit_seam` calling `loop_replay` with `limit: 200`.
- `omp-plugin/scripts/substrate_subgraph.py`: `enabled`, `subgraph_name`, `graph_id`, `compose`, and `check_seam` calling `subgraph_instantiate`.
- `omp-plugin/scripts/substrate_verdicts.py`: `enabled`, `shortfall`, `finding_args`, and `record_run`; `record_run` calls `verdict_record` and `verdict_trace` and can emit finding, fix, and rereview records.
- `omp-plugin/scripts/suite_route.py`: `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `self_test`, and CLI `main` supporting task text, `--shape`, `--json`, `--explain`, `--log`, and `--self-test`.
- `omp-plugin/scripts/suite_route.ts`: `cueHead`, `scoreEntry`, `route`, `selfTest`, and `main` supporting task text, `--shape`, `--json`, `--self-test`, and `--help`; no `routeWithSelection` or selection-log functions are defined in the portion shown.

## Contracts

- Substrate adapters gate on trimmed, case-insensitive environment values: most require exactly `on`; `omp-plugin/scripts/substrate_precedent.py` accepts only `advise` or `apply`; `omp-plugin/scripts/substrate_receipt.py` accepts `1`, `true`, `yes`, or `on`.
- When disabled, `check_seam`-style functions return `None` before constructing a client or calling `degrade`; `record_run` returns `{"status": "off"}`, and `report` returns without starting its sender thread.
- When enabled but a required graph, node, programme, or subgraph name is blank, the adapters return status `unbound` without calling `degrade`; `substrate_verdicts.py` instead treats the graph as optional and returns `no-pr` when `repo` or `pr` is `None`.
- Degraded client answers map to `unknown` in `substrate_health.py` and to `unavailable` in the phase-entry, programme, replay, and subgraph adapters. In `seam_check`, any halt reason takes precedence over `unknown`, budget `warn` rows add reasons but keep status `ok`, and reasons are truncated to 200 characters.
- `substrate_replay.py` returns `baseline` for a missing or malformed stored digest, `match` for an equal digest, `advanced` only when the step count increases, and `drift` otherwise; `drift` and `match` keep the stored baseline, while the returned digest is truncated to 16 characters.
- `substrate_precedent.py` treats a precedent as binding only when `recommendation` is `answer-from-precedent` and `best` is truthy; `apply_option` returns a key only for binding decisions whose normalized `top_answer` equals an option label.
- `substrate_receipt.py` maps run statuses through `OUTCOMES`, clamps duration to `0..MAX_DURATION_MS`, sends from a daemon thread, joins for `TIMEOUT_S` (1.5), and suppresses exceptions in `report`; `_send` catches exceptions and prints only the exception type name to stderr.
- `suite_route.py` and `suite_route.ts` score cue patterns only over `cue_head`/`cueHead` text bounded by `MAX_CUE_CHARS` (4096), add weight 5 for a bare entry name searched over the full text, use `CONFIDENCE_THRESHOLD` 2, and break score ties by the fixed `PRIORITY` order. In `route_with_selection`, an explicit bare name wins, a top-score tie at or above threshold returns `ambiguous` with `entry: None`, and a below-threshold top score returns `fallback`.

## Connections

- All Python Substrate adapters insert their own directory into `sys.path` and import `substrate_client`; when no client is injected, they construct `SubstrateClient.from_env` from the supplied environment mapping. `substrate_receipt.py` imports `substrate_client` inside `_send`.
- Inputs come from environment variables named in each module (for example `GSD_SUBSTRATE_HEALTH`, `GSD_SUBSTRATE_GRAPH_ID`, `GSD_SUBSTRATE_NODE_ID`, `GSD_SUBSTRATE_PROGRAMME_ID`, `SUBSTRATE_CAPTURE_TOOLS`) and from caller-supplied records, questions, and results; no other local modules are imported besides the standard library and `substrate_client`.
- `substrate_replay.py` reads and writes `.gsd/substrate-replay.json` under a caller-supplied root; `suite_route.py` appends and reads JSONL selection logs at a caller-supplied path. `substrate_verdicts.py` builds GitHub PR URLs as `[link removed]`.
- `suite_route.py` and `suite_route.ts` each embed their own `_ENTRIES`/`ENTRIES` table with `entry`, `shape`, `workbook`, `done_check`, and weighted regex patterns, plus a separate `PRIORITY` list.

## Review notes

- Check that any change to entry names, patterns, weights, `PRIORITY`, `CONFIDENCE_THRESHOLD`, or `MAX_CUE_CHARS` is made in both `suite_route.py` and `suite_route.ts`, and that the embedded self-test cases still agree; the Python `--explain` path returns exit 1 for `fallback` or ambiguous selections while the task/`--shape` paths return 1 only for `fallback`.
- Check environment-variable names and gating values against every adapter, especially the differing `substrate_precedent.py` modes and `substrate_receipt.py` truthy set, and verify the no-call behavior when off or unbound using the `_Recording` test doubles.
- In `substrate_health.py`, verify halt precedence, per-scope exceeded-budget reasons, and the 200-character reason truncation; in `substrate_replay.py`, verify baseline movement only for `baseline` and `advanced`, and that a malformed store file loads as `{}`.
- In `substrate_verdicts.py`, verify that summaries contain only checklist identifiers from `shortfall`, that truncated summaries at `SUMMARY_MAX` drop the last lack match in `_lacks_of`, and that fix/rereview refs remain stable for identical inputs.
- In `substrate_receipt.py`, the portion shown indexes `record["prompt"]`, `record["selection"]`, `record["transitions"]`, and `record["status"]` directly in `capture`, so malformed records fail inside `capture` and are only contained by the suppression in `report` and the catch in `_send`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/substrate_health.py`
- `omp-plugin/scripts/substrate_phase_entry.py`
- `omp-plugin/scripts/substrate_precedent.py`
- `omp-plugin/scripts/substrate_programme.py`
- `omp-plugin/scripts/substrate_receipt.py`
- `omp-plugin/scripts/substrate_replay.py`
- `omp-plugin/scripts/substrate_subgraph.py`
- `omp-plugin/scripts/substrate_verdicts.py`
- `omp-plugin/scripts/suite_route.py`
- `omp-plugin/scripts/suite_route.ts`
