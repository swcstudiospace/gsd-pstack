# Deterministic replay digest compare at phase audit (C2c)

Core consumer of Substrate 40 Phase 6 F29 (`loop_replay`). At the phase-audit seam the runner replays the run's loop from its ledger and compares the digest with a stored baseline, proving the replay is deterministic and the ledger has not changed under the same events.

## Switches (off by default)

- `GSD_SUBSTRATE_REPLAY=on` enables the audit. Any other value makes no Substrate call and reads no state file.
- `GSD_SUBSTRATE_GRAPH_ID` names the run's Substrate loop graph. Blank while enabled: `unbound`, no call.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured is a degraded answer.

Substrate serves `loop_replay` only when its own `SUBSTRATE_LOOP_REPLAY` flag is on.

## Where it runs, and the verdicts

At `phase-audit`, before the seam's attachments dispatch (so the evidence exists whatever the audit itself decides). Baselines live in `.gsd/substrate-replay.json` under the repo root, keyed by graph, holding `{digest, total_steps}`.

- `baseline`: first sight of this graph; stored.
- `match`: the digest is unchanged.
- `advanced`: the loop gained steps (a new digest at a higher step count); the baseline moves.
- `drift`: a different digest at the same step count, or fewer steps than baseline — the ledger changed under the same events, or events were lost. The baseline is kept, so drift repeats until a human clears the store.
- `unavailable` / `unbound`: recorded with the reason; nothing is stored.

Each verdict (digest prefix, step count, the replay's own `clean` flag and finding count) is appended to the phase record's `replay_audits`. The audit never blocks a phase: drift is evidence for the audit, not a verdict by itself.

## Limits

- The digest covers loop transitions only, not the work between them.
- One baseline per graph; clearing `.gsd/substrate-replay.json` resets it.
- A graph too large for one bounded Substrate read is refused there and records `unavailable` here.
- Not exercised against a live Substrate in this change.
