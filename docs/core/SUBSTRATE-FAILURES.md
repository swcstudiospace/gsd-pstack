# Failure-mode pre-flight and recording in the Core flow (C2e)

Core consumer of Substrate 40 Phase 6 F32 (`failure_preflight`, `failure_record`). Both directions against Substrate's failure-mode library.

## Switches (off by default)

- `GSD_SUBSTRATE_FAILURES=on` enables pre-flight and recording. Any other value makes no Substrate call and changes nothing.
- `GSD_SUBSTRATE_GRAPH_ID` and `GSD_SUBSTRATE_NODE_ID` optionally bind a recording to this run's loop and phase node. A recording naming a graph Substrate does not grant is refused there and reported unavailable here.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured is a degraded answer.

Substrate serves the tools only when its own `SUBSTRATE_FAILURE_MODES` flag is on.

## Pre-flight

At `pre-discuss`, before the seam's attachments are dispatched, the runner asks which known failure patterns look like this seam's work (phase = the seam name). The summary — risk and the top patterns with their classes, counts and remedies — is appended to the phase record's `failure_preflights`. It never blocks a phase.

## Recording

A failure is distilled into the library when:

- Substrate's loop-health advice halts the phase at a seam (the halt reasons become the message), or
- a seam's attachment dispatch fails (the blocked reason becomes the message).

The class is inferred from the message by keyword rules (budget, churn, stall, conflict, gate-fail, infra, spec, else other), the seam is the phase, and the message is collapsed to at most 240 characters, so Substrate's normalisation keys the pattern. A recording never changes the phase's outcome.

## Limits

- Classification is keyword matching on reason text, not a diagnosis.
- Pre-flight describes the seam by name only (no work description text is sent).
- Not every failure path records: a deliberate human pause (HITL) is not a failure and is not recorded.
- Not exercised against a live Substrate in this change.
