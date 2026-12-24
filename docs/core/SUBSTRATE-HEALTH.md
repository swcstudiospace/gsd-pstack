# Substrate loop health at the phase seams (C1b)

Core consumer of Substrate 40 Phase 6 F10/F35 (`loop_health`, `loop_budget`). Substrate measures a loop; the Core runner decides whether the phase continues. Substrate never blocks anything itself.

## Switches (both off by default)

- `GSD_SUBSTRATE_HEALTH=on` enables the checks. Any other value makes no Substrate call and changes nothing.
- `GSD_SUBSTRATE_GRAPH_ID` names the Substrate loop graph this run belongs to (one per run). Enabled with it blank, the verdict is `unbound`: no call, recorded once in the run record.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured is a degraded answer, which proceeds.

Substrate serves `loop_health` and `loop_budget` only when its own `SUBSTRATE_LOOP_HEALTH` and `SUBSTRATE_LOOP_BUDGET` flags are on.

## Where it runs

At the four phase seams of the flow (`pre-discuss`, `post-plan`, `post-execute`, `phase-audit`), before each seam's attachments are dispatched. A seam already recorded as done is not checked again.

## Verdicts

- **halt**: `loop_health` reports `halt.advised`, or convergence `stalled`, `churning` or `exhausted`; or `loop_budget` reports a budget `exceeded`. The phase is blocked through the HITL queue with one question (`Continue past this halt`), its record carries `substrate_halt`, and the run returns `blocked_hitl`.
- **unknown**: a Substrate answer degraded (unreachable, disabled tool, malformed, not configured). The phase proceeds. A Substrate outage never stops a loop.
- **ok**: nothing to report. A budget at `warn` adds a reason and stays ok.

Halt wins over unknown. Every check is appended to the phase record (`substrate_health`) with its reasons (at most 200 characters each).

## Resuming

The halt question has two options. `continue` passes that seam once and is recorded as `continued`. `hold` (or any other answer) re-checks the seam: the phase blocks again, with a new question, while Substrate still advises the halt, and proceeds if the advice has cleared. An unanswered question keeps the phase blocked.

## Limits

- Budgets are consulted at loop and node scope alike (substrate returns every scope for the graph); an exceeded node budget halts with its scope named.
- One Substrate graph per run.
- The halt is advice that the Core runner enforces; a halt advice written by `loop_health advise:true` stays on the Substrate ledger whatever the human decides.
- Not exercised against a live Substrate in this change.
