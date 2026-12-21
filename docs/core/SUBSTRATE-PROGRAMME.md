# Programme consumers in the Core flow (C3)

Core consumers of Substrate 40 Phase 6 F27/F28/F38: cross-loop dependency holds, the estate programme frontier, and composing a published subgraph into a run's loop. Three opt-ins, each off by default; each needs its Substrate-side flag on (`SUBSTRATE_LOOP_DEPENDENCIES`, `SUBSTRATE_PROGRAMME_GRAPH`, `SUBSTRATE_SUBGRAPH_LIBRARY`) and the usual `SUBSTRATE_MCP_URL`/bearer for `substrate_client.py`. A degraded answer never changes a phase's course except where stated.

## Cross-loop dependencies (`GSD_SUBSTRATE_DEPENDENCIES=on`)

- `GSD_SUBSTRATE_DEPENDS_ON` lists what this run waits on: comma-separated `graph` or `graph@node` entries. At pre-discuss the runner declares each one (`loop_dependency_declare`) once per run record; a failed declaration is recorded per target and proceeds.
- At `post-plan` and `post-execute` the runner asks `loop_dependencies` for this run's graph (and node, when `GSD_SUBSTRATE_NODE_ID` is set). A held node blocks the phase through the HITL queue with the waits named; `continue` passes that seam once, `hold` re-checks. Verdicts land in `loop_dependency_holds`.
- This is the runner-side honor system. Substrate's own `graph_claim` gate under `enforce` is the hard version for nodes claimed through Substrate.

## Programme frontier (`GSD_SUBSTRATE_PROGRAMME=on`)

`GSD_SUBSTRATE_PROGRAMME_ID` names the programme graph. At pre-discuss the runner fetches `programme_frontier` and records the estate summary (member/landed/frontier/blocked counts, landed members, members waiting on other members, hidden count) in `programme_frontiers`. Advisory only; it never blocks.

## Subgraph compose (`GSD_SUBSTRATE_SUBGRAPH=on`)

`GSD_SUBSTRATE_SUBGRAPH_NAME` names a library entry; `GSD_SUBSTRATE_GRAPH_ID` is the target graph (and `GSD_SUBSTRATE_REPO` its repository when set, else the entry's source repository applies). At pre-discuss, once per run record, the runner calls `subgraph_instantiate`: a fresh graph is registered with rewritten node ids and pending states (`composed`), an existing target is the idempotent `exists` outcome, and anything else records `unavailable`. The verdict is stored as `subgraph_composed`.

## Limits

- One graph and one node binding per run, as in the other consumers.
- Dependency targets are declared at graph/node granularity only; malformed entries are skipped, never sent.
- Not exercised against a live Substrate in this change.
