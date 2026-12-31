<!-- openwiki:v1 {"module":"omp-plugin/scripts (18/21)","sourcesHash":"b0a5a31f385ca8f48d979541a0b20d3452eb6768cdbfdcf9acc25a4d065db959","sourceSha":"dcd504189aa462d39d876ab477490d38377f1f54","sources":["omp-plugin/scripts/substrate_health.py","omp-plugin/scripts/substrate_phase_entry.py","omp-plugin/scripts/substrate_precedent.py","omp-plugin/scripts/substrate_programme.py","omp-plugin/scripts/substrate_receipt.py","omp-plugin/scripts/substrate_replay.py","omp-plugin/scripts/substrate_subgraph.py","omp-plugin/scripts/substrate_verdicts.py","omp-plugin/scripts/suite_route.py","omp-plugin/scripts/suite_route.ts"]} -->
# omp-plugin/scripts (18/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `omp-plugin/scripts` contains opt-in Substrate consumers for Core phase seams and the deterministic gsd-poteto suite router in Python and TypeScript.

### Interface

- `omp-plugin/scripts/substrate_health.py`: `enabled`, `graph_id`, `seam_check`, `check_seam`, `halt_question`; CLI supports only `--self-test`, otherwise usage to stderr and exit 2.
- `omp-plugin/scripts/substrate_phase_entry.py`: `enabled`, `graph_id`, `node_id`, `fetch_brief`, `check_seam`; same CLI shape.
- `omp-plugin/scripts/substrate_precedent.py`: `mode`, `graph_id`, `query_for`, `consult`, `summary_text`, `decide`, `record_consult`, `apply_option`, `mirror_ask`, `mirror_answer`; same CLI shape.
- `omp-plugin/scripts/substrate_programme.py`: `enabled`, `programme_id`, `fetch_summary`, `check_seam`; `omp-plugin/scripts/substrate_subgraph.py`: `enabled`, `subgraph_name`, `graph_id`, `compose`, `check_seam`; `omp-plugin/scripts/substrate_replay.py`: `enabled`, `graph_id`, `compare`, `replay_digest`, `load_store`, `save_store`, `audit_seam`; all with `--self-test`-only CLIs.
- `omp-plugin/scripts/substrate_receipt.py`: `enabled`, `capture`, `report`; `report` starts a daemon thread for `_send` and joins it for `TIMEOUT_S = 1.5`.
- `omp-plugin/scripts/substrate_verdicts.py`: `enabled`, `shortfall`, `finding_args`, `record_run`; same CLI shape.
- `omp-plugin/scripts/suite_route.py`: `cue_head`, `entry_hits`, `score_entry`, `route`, `route_with_selection`, `append_selection_log`, `read_selection_log`, `self_test`, `main`, plus `_ENTRIES`, `PRIORITY`, `CONFIDENCE_THRESHOLD`, `MAX_CUE_CHARS`, `ENTRY_KEYS`; CLI takes task text, `--shape`, `--json`, `--explain`, `--log`, `--self-test`.
- `omp-plugin/scripts/suite_route.ts`: internal `cueHead`, `scoreEntry`, `route`, `selfTest`, `main`; CLI takes task text, `--shape`, `--json`, `--self-test`, `--help`. In the given sources, external callers are not shown; internal callers are the `main` functions, `_self_test`/`self_test`/`selfTest` fixtures, and sibling functions within each file.

### Contracts

- Enablement is exact after trim and case-folding: most Substrate modules require `on`; `omp-plugin/scripts/substrate_precedent.py` requires `advise` or `apply`; `omp-plugin/scripts/substrate_receipt.py` accepts `1`, `true`, `yes`, `on`. Off returns `None`, `{"mode": "off", ...}`, `{"status": "off"}`, or no-op `report`, with no client call in the code paths shown.
- Missing required identifiers return `unbound` without a client call: graph in health, replay, subgraph; graph or node in phase entry; programme id in programme; name or graph in subgraph. In precedent, `mirror_ask` returns `unbound` without a graph, while `decide` still consults without requiring a graph.
- Degraded client answers map to `unknown` in health when no halt exists, and to `unavailable` in phase entry, programme, replay, subgraph, and the first `verdict_record` call in verdicts. Health gives `halt` precedence over `unknown`; budget `warn` rows add reasons but keep status `ok`; health reasons are truncated to 200 characters.
- Replay `compare` returns `baseline` for missing or non-string stored digest, `match` for equal digest, `advanced` only for a different digest with strictly greater integer `total_steps`, otherwise `drift`; `drift` and `match` keep the stored baseline, `baseline` and `advanced` replace it. `load_store` returns `{}` on `OSError` or `ValueError`; `save_store` suppresses `OSError`.
- Verdicts `finding_args` returns `None` when `shortfall` is empty; otherwise the ref is a sanitized, 120-character-truncated string containing repo, PR number, and the first 12 hex characters of the SHA-256 of sorted shortfall identifiers, and the summary is truncated to 200 characters. `record_run` returns `no-pr` without a client call when repo or PR is `None`, records a finding when one exists, then calls `verdict_trace`, records `fix` nodes for open findings whose parsed lacks are not wholly in the current shortfall, and records `rereview` nodes grouped as `resolved` or `unresolved` for `fixed` findings and newly fixed refs.
- Receipt `capture` maps `done`/`blocked`/`failed` through `OUTCOMES`, clamps duration to `0..MAX_DURATION_MS`, and hashes canonical JSON of prompt plus tool only when selection mode is `explicit`. `report` suppresses exceptions around thread creation, start, and join; `_send` catches `Exception` and prints only the exception type name to stderr.
- Suite routing scores entries by summed regex weights over `cue_head` text, plus 5 for a bare entry-name match searched against the full text. `route` picks highest score, ties by `PRIORITY`, and returns `fallback` below threshold 2. `route_with_selection` in the Python file returns `explicit` for the earliest bare name, `fallback` below threshold, `ambiguous` with `entry: None` for tied top scores at or above threshold, otherwise `autonomous`. Python CLI exit is 0 for a non-fallback entry, 1 for fallback, 2 for usage errors via argparse; TypeScript `main` returns 0, 1, or 2 by the same matched/fallback/usage distinction in its own argument parser.

### Connections

- All Substrate modules except `omp-plugin/scripts/substrate_receipt.py` insert their own directory into `sys.path` and import `substrate_client`; receipt imports it inside `_send`. They construct `substrate_client.SubstrateClient.from_env(dict(env))` when no client is injected and call `client.degrade` with tool names `loop_health`, `loop_budget`, `phase_entry`, `gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`, `programme_frontier`, `events_emit`, `loop_replay`, `subgraph_instantiate`, `verdict_record`, and `verdict_trace`. `substrate_client.Answer` is used directly in tests and in `substrate_receipt.py` handling.
- Environment names used are `GSD_SUBSTRATE_HEALTH`, `GSD_SUBSTRATE_PHASE_ENTRY`, `GSD_SUBSTRATE_PRECEDENT`, `GSD_SUBSTRATE_PROGRAMME`, `GSD_SUBSTRATE_REPLAY`, `GSD_SUBSTRATE_SUBGRAPH`, `GSD_SUBSTRATE_VERDICTS`, `GSD_SUBSTRATE_GRAPH_ID`, `GSD_SUBSTRATE_NODE_ID`, `GSD_SUBSTRATE_PROGRAMME_ID`, `GSD_SUBSTRATE_SUBGRAPH_NAME`, `GSD_SUBSTRATE_REPO`, `GSD_SUBSTRATE_PROJECT`, `SUBSTRATE_CAPTURE_TOOLS`, and `SUBSTRATE_SESSION_ID`.
- `omp-plugin/scripts/substrate_replay.py` reads and writes `root / Path(".gsd") / "substrate-replay.json"`. `omp-plugin/scripts/suite_route.py` `append_selection_log` creates parent directories and appends one JSON line; `read_selection_log` raises `ValueError` naming the 1-based line number for malformed JSON or non-object lines. The TypeScript router has no selection-log functions in the given source.

### Review notes

- Check parity between `omp-plugin/scripts/suite_route.py` and `omp-plugin/scripts/suite_route.ts` for `_ENTRIES`/`ENTRIES`, pattern weights, `PRIORITY`, threshold, bare-name scoring, and `cue_head`/`cueHead` truncation; the Python head slices the string, the TypeScript head first matches `CUE_HEAD` by code points but tests `text.length` and `charAt` by UTF-16 units.
- Check any change to client behaviour: most seam functions do not catch exceptions from `client.degrade` or `SubstrateClient.from_env`, so only `answer.ok is False` paths produce the degraded statuses above.
- Check truncation interactions: health drops reason text after 200 characters; verdicts `_lacks_of` discards the last parsed lack when summary length is at least 200; precedent truncates statement, scope, labels, answer, and mirror fields at fixed limits.
- Check subgraph `compose`: any degraded reason containing the substring `exists` becomes status `exists`, all other degraded answers become `unavailable`.
- Check receipt record-shape assumptions: `capture` indexes `record["prompt"]`, `record["selection"]["mode"]`, `record["transitions"][0]`, and `record["transitions"][-1]`, and `_instant` parses only `%Y-%m-%dT%H:%M:%SZ`; failures surface only as suppressed or stderr-warning paths through `report`.
- Check precedent `apply_option`: it requires status `binding` and a normalized top answer equal to a normalized option label; it returns the first matching option key.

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
