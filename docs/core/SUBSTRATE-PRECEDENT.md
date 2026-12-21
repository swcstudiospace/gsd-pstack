# Gate-precedent consult before a HITL question (C2f)

Core consumer of Substrate 40 Phase 6 F30 (`gate_precedent`, `gate_precedent_record`). Before `hitl_queue.enqueue` stores a blocking question, the runner asks Substrate whether the same question was already ruled on the HTIL bus.

## Switches (off by default)

- `GSD_SUBSTRATE_PRECEDENT=advise` enables the consult. Any other value makes no Substrate call and enqueues exactly as before.
- `GSD_SUBSTRATE_GRAPH_ID` optionally binds the consult record (`gate_precedent_record`, `applied: false`); without it the consult still happens and only the record is skipped.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured or degraded is a no-op consult.

Substrate serves the tools only when its own `SUBSTRATE_GATE_PRECEDENT` flag is on (and the index is configured, where the bus lives).

## Behaviour

The question (scope as header, statement as question, option labels) is looked up. On a match, one line is appended to the stored question's context: confidence (binding only for identical shape, at least two unanimous rulings within 180 days, applicable), ruling count, agreement, latest ruling time and the top answer. The question is still enqueued open for a human — the queue accepts human answers only, by design, and this consult never answers it. When a graph is bound, the consult itself is recorded (`applied: false`, from the matched rulings' question ids).

## Apply mode: blocked on a decision

`GSD_SUBSTRATE_PRECEDENT=apply` currently behaves as advise plus an explicit marker in the context when a binding precedent exists: applying it would require `hitl_queue.answer_question` to accept a non-human source, which its rules refuse ("an autonomous path never fabricates an answer"). Relaxing that rule — accepting source `substrate-precedent` for binding matches — is an owner decision, not taken in this change.

## Pool limitation

Precedent covers rulings made on the substrate HTIL bus (`htil_ask`/`htil_answer` by substrate-native agents). Core's own queue rulings are not mirrored to the bus, so they never enter the pool. Mirroring (ask and answer) would create a second queue with divergence risk between the bus item and the local record; it is a separate owner decision.

## Limits

- Consult only ever reads; the only write is the consult record.
- A failing consult module is caught at the enqueue seam: enqueue still succeeds, unchanged.
- Not exercised against a live Substrate in this change.
