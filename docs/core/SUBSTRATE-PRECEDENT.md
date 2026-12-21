# Gate precedent, apply and HTIL mirroring in the Core flow (C2f)

Core consumer of Substrate 40 Phase 6 F30 (`gate_precedent`, `gate_precedent_record`, `htil_ask`, `htil_answer`). Before `hitl_queue.enqueue` stores a blocking question, the runner consults substrate precedent; the ask and its ruling are mirrored to the HTIL bus so Core rulings enter the precedent pool.

## Switches (off by default)

- `GSD_SUBSTRATE_PRECEDENT=advise|apply` (trimmed, case-insensitive) enables the consult and mirroring. Any other value makes no Substrate call and changes nothing.
- `GSD_SUBSTRATE_GRAPH_ID` binds mirroring and the application record. Without it, advise still consults (context summary only).
- `GSD_SUBSTRATE_PROJECT` optionally names the project on mirrored asks (default `gsd-pstack`).
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured is a degraded answer: no summary, no answer, mirror recorded unavailable, queue unchanged.

Substrate serves the tools only with its flags on (`SUBSTRATE_GATE_PRECEDENT`; the HTIL bus needs the index).

## Advise (both modes)

The question (scope as header, statement as question, option labels) is looked up. On a match one line lands in the stored question's context: confidence, ruling count, agreement, latest ruling time, top answer. The consult is recorded (`gate_precedent_record`, `applied: false`) when a graph is bound.

## Apply (`apply` mode only, audit-or-nothing)

A binding precedent (identical shape, at least two unanimous rulings within 180 days, applicable — the substrate's rule) whose top answer matches an offered option label answers the question with source `substrate-precedent`, but only after the application record (`applied: true`, with the answer) succeeds; no record, no answer. Anything weaker falls back to advise and stays open for a human.

The queue's answer rule is unchanged in shape: sources accepted are `human` and `substrate-precedent` only; every other autonomous source is refused. The queue cannot verify the precedent itself — the `gate_precedent_record` note is the audit trail, which is why the record must succeed first.

## Mirroring

On enqueue (and on a deduped re-enqueue whose mirror is missing) the question is asked on the bus (`htil_ask`); on answer (human or precedent) the ruling is mirrored back (`htil_answer`, `answered_by` = `human` or `substrate-precedent`). Linkage lives in `.gsd/_hitl/substrate-mirror.json`. Mirroring is best-effort: failures are recorded there and never break the local queue.

The local queue stays canonical: a bus answer by an operator does not resume a Core phase — only the local answer does. Precedent-applied answers are mirrored too (their `answered_by` says so); they cannot bootstrap binding alone, since binding already requires two unanimous bus rulings before the first application.

## Limits

- Consult needs the substrate's strict binding rule; advisory matches never auto-answer.
- One graph binding per run, as in the other consumers.
- Not exercised against a live Substrate in this change.
