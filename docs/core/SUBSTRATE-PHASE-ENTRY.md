# Memory-conditioned phase entry in the Core flow (C2b)

Core consumer of Substrate 40 Phase 6 F31 (`phase_entry`). At the seams where a phase is entered, the runner fetches the brief Substrate assembles from recall of similar past phases and records it in the run record.

## Switches (both off by default)

- `GSD_SUBSTRATE_PHASE_ENTRY=on` enables fetching. Any other value makes no Substrate call and changes nothing.
- `GSD_SUBSTRATE_GRAPH_ID` names the run's Substrate loop graph; `GSD_SUBSTRATE_NODE_ID` names the phase node this run executes (for example `ut-1/execute`). Enabled with either blank, the verdict is `unbound` and no call is made.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured is a degraded (unavailable) answer.

Substrate serves `phase_entry` only when its own `SUBSTRATE_PHASE_ENTRY` flag is on; the failure section of the brief also needs `SUBSTRATE_FAILURE_MODES` on the Substrate side.

## Where it runs

At `pre-discuss` and `post-plan`, after the loop-health seam check and before that seam's attachments are dispatched. A seam already recorded as done is not fetched again.

## What is recorded

Each fetch appends one entry to the phase record's `phase_entries`: how many similar phases were recalled, how many worked and failed, the median cost over those carrying a spend, the failure risk, and the top failure pattern (key, count, remedies). A degraded answer records `unavailable` with its reason.

The brief never blocks a phase and is not injected into worker prompts in this change: it is recorded for the phase's own context and for the human reading the run record.

## Limits

- One graph and one node per run (the env bindings above).
- Similarity on the Substrate side is node id / step name; spend exists only where the ledger carries usage.
- Not exercised against a live Substrate in this change.
