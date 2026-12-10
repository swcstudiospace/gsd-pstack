# Subtask verdict schemas (Omp)

Grounding: `workbook-routing.md` and `verification-protocol.md` in this directory.
Upstream playbook mechanics live under `plugins/pstack/skills/poteto-mode/playbooks/` and are
referenced by path only, never copied. Omp-side terms below (`workpool item`, `yield`,
`orchestrator joins at the gate`, `Main-agent verification at join`) mean exactly what those
two docs define.

## 1. Subtask record

A subtask is one verifiable unit (verification-protocol: smallest unit ending in a checkable
state, one change per unit). The orchestrator holds the ordered list; the assignment's workpool
item order is the execution order (workbook-routing: `todolist` maps to workpool item order).

Fields:

| Field | Required | Meaning |
|---|---|---|
| `phase-id` | yes | Parent phase from the staged plan (`multi-phase-plan.md` shape when routed there). |
| `subtask-id` | yes | Stable id within the phase; used as the workpool item key. |
| `prompt-pointer` | yes | Pointer to the worker brief kickoff line (`worker-omp.md` path plus goal and task). The brief itself is not copied into the record. |
| `domain-agent-id` | yes | Omp workpool item or child worker under the assigning orchestrator (workbook-routing Cursor-to-Omp mapping for `poteto-agent`). |
| `depends-on` | yes (may be empty) | List of `subtask-id`s whose verdicts must be `pass` first. |
| `timeout` | yes | Wall-clock budget for one attempt; the orchestrator cancels and records a failed check on expiry. |
| `retry-budget` | yes | Max retries for transient failures only (see section 4). |
| `idempotency-key` | yes | Stable key per `subtask-id` + attempt input hash; a retried worker reuses it so reruns do not double-apply. |

Ready-queue rule: a subtask runs only after every entry in `depends-on` has a `pass` verdict.
A subtask whose dependency has a persistent `fail` verdict never becomes ready; the
orchestrator marks it `blocked` and aggregates per section 4 instead of advancing past the red
unit (verification-protocol: do not advance past a red unit by folding its fix into a later one;
fix at the point of failure).

## 2. Strict verdict object

Returned as the item `yield` data (workbook-routing: one `yield` per item). Bare success
strings (`"done"`, `"pass"`, `"ok"`) are rejected at the wrapper boundary; the wrapper accepts
only an object with all fields below.

| Field | Required | Meaning |
|---|---|---|
| `status` | yes | `pass` or `fail`. No other value. |
| `checks-run` | yes | Each check actually executed against the real artifact (verification-protocol per-unit real-artifact gate): command or script, head/commit, and observed result. A passing compile, file timestamp, cached log, or self-report alone is not a check. |
| `file-refs` | yes (may be empty with reason) | Files changed or read as evidence, with diff ranges where applicable. |
| `test-refs` | yes (may be empty with reason) | Tests or scripted checks run, so the reviewer can rerun them (verification-protocol: where the check can be scripted, script it). |
| `workbook-id` | yes | Workbook the subtask belongs to; part of the correlation set (section 3). |
| `unresolved-items` | yes (may be empty) | Anything not proven: failed checks, skipped checks with cause, open questions. An empty list asserts nothing is left unproven. |

Evidence placement follows the evidence location rule: short proof (command plus result, diff
range, measured value) inline in the verdict; long proof (full logs, wide tables) in
`.planning/` or `omp-plugin/` scratch space or a PR comment, with only the pointer inline
(worker-omp brief carries the same rule for PR bodies). A verdict without a pointer to
real-artifact evidence is incomplete: it must state what was run, at which head, and what was
observed.

## 3. Correlation-id set

Propagated through logs, verdicts, tracking rows, and PR bodies:

- `run-id` — one unattended run to completion (`autonomous-run.md` shape when routed there).
- `phase-id` — parent phase (section 1).
- `subtask-id` — unit within the phase (section 1); the workpool item key.
- `workbook-id` — workbook owning the phase.
- `linear-sub-issue-key` — Linear Sub-Issue key for the subtask (e.g. `SPE-xxxxx`).

Workers include the full set in every log line prefix and in the verdict object. The
orchestrator copies the set into tracking rows and into PR bodies opened via the `opening-a-pr.md`
shape, so Main-agent verification at join can match each yield to its plan entry, its evidence,
and its Sub-Issue.

## 4. Aggregation under partial completion

The orchestrator joins at the gate (workbook-routing `run_in_background` mapping: background
bash job plus `wait`, or a workpool item; orchestrator joins at the gate) and collects one
strict verdict per subtask, in workpool order, so the join verifies in order
(verification-protocol: each unit yielded separately).

- Collect all verdicts; completed `pass` work is kept and never re-run or dropped because a
  sibling failed.
- Transient failure (timeout, lost worker, infrastructure flake): retry the same subtask under
  its `idempotency-key`, bounded by its `retry-budget` with exponential backoff. Question the
  observation method before the system: confirm the check ran at this head, against this
  artifact, before concluding the work is broken.
- Persistent failure (red check after budget exhausted, or a real-artifact gate failure that
  reproduces): mark the subtask `fail` with its verdict and unresolved items; mark
  downstream dependents `blocked`; keep all `pass` verdicts intact.
- A `fail` verdict on the verification step triggers the q1 retry-then-decide path: exhaust
  the retry budget first, then decide (fix at the point of failure, land a scoped fix, or
  escalate) rather than folding the fix into a later unit.

## 5. Isolation default

Branch-per-subagent plus single-writer aggregation. Each domain worker edits only its own
branch; only the orchestrator writes the aggregated state (verdict rollup, tracking rows, PR
body). This is the Omp form of one-change-per-unit sequencing: parallel units stay independent
until the join, and Main-agent verification at join sees one ordered evidence trail.

30 is an upper bound on concurrent domain workers, not a target. Stay at or below the smallest
count the ready queue (section 1) and the join's verification capacity support.
