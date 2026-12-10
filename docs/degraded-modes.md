# Degraded modes (Omp)

Grounding: `omp-plugin/docs/verification-protocol.md` and
`omp-plugin/docs/subtask-verdict-schemas.md`. Nothing from upstream playbooks is
copied here; this file states the Omp-side degraded-mode matrix, HITL contract,
merge gating, and validation rules only. Section references below point at the
exact doc/section that defines each behavior.

## 1. Degraded-mode matrix

| Condition | Behavior | Visibility | Defined by |
|---|---|---|---|
| Tracking offline (Linear / tracking rows unwritable) | Queue writes as sync debt; keep `pass` verdicts intact; reconcile on rerun (resume from ROADMAP, never re-run or drop completed work) | Sync-debt queue + reconciliation pointer in the next yield / tracking row | verification-protocol § State transitions (partial completion persists, resumes from ROADMAP on rerun); subtask-verdict-schemas § 4 (completed `pass` work is kept and never re-run or dropped) |
| Review / CI unavailable | Block merge only; units still end in a real-artifact check and yield strict verdicts with evidence pointers | Verdict `unresolved-items` records the skipped review/CI check with cause; merge stays red until review + CI pass | verification-protocol § Per-unit real-artifact gate (each unit ends in a check against the real artifact); subtask-verdict-schemas § 2 (strict verdict object; skipped checks listed with cause; a verdict without real-artifact evidence is incomplete) |
| Poteto-mode unavailable (workbook routing / playbook mechanics unreachable) | Fail verification explicitly: no silent pass, no folded-in fix; record `fail` with error context | `fail` verdict with `checks-run`, `unresolved-items`, and error context; downstream dependents marked `blocked` | verification-protocol § Verifiable-unit sequencing (do not advance past a red unit); subtask-verdict-schemas § 1 ready-queue rule (dependency with persistent `fail` never becomes ready; mark `blocked`) + § 4 aggregation under partial completion |
| Reduced Swarm capacity (fewer concurrent workers than the ready queue allows) | Lower concurrency to what the ready queue and the join's verification capacity support; continue independent lines, stop only the failed line | Ready-queue depth + active worker count in orchestrator state; phase failure records error context and continues independent lines | verification-protocol § State transitions (phase failure stops that line, records error context, continues independent lines); subtask-verdict-schemas § 5 isolation default (30 is an upper bound, stay at or below what the ready queue and join verification capacity support) + § 1 ready-queue rule |

Rules that apply in every degraded mode:

- One change per unit, then that unit's check, before starting the next
  (verification-protocol § Verifiable-unit sequencing).
- Short proof inline in the yield, long proof in `.planning/` or `omp-plugin/`
  scratch space or a PR comment with only the pointer inline; a yield without a
  pointer to real-artifact evidence is incomplete
  (verification-protocol § Evidence location rule; subtask-verdict-schemas § 2).
- Question the observation method before the system: confirm the check ran at
  this head, against this artifact, before concluding the work is broken
  (verification-protocol § Per-unit real-artifact gate; subtask-verdict-schemas
  § 4 transient-failure handling).
- Retry-then-decide: a verification failure never marks the unit complete
  immediately; one bounded retry (transient failures bounded by `retry-budget`
  with exponential backoff under `idempotency-key`), then escalate to HITL
  grey-area acceptance; record both verdicts in STATE
  (verification-protocol § Retry-then-decide rule (HITL q1 settled 2026-12-10);
  subtask-verdict-schemas § 4).

## 2. HITL contract

Blocking-only policy: HITL questions block the asking unit only. Independent
lines continue; nothing advances past a red unit by folding its fix into a later
one (verification-protocol §§ Verifiable-unit sequencing, Retry-then-decide
rule; subtask-verdict-schemas §§ 1, 4). HITL is the escalation point after the
retry budget is exhausted — fix at the point of failure, land a scoped fix, or
escalate (subtask-verdict-schemas § 4).

Every HITL question carries:

- Context: what was run, at which head, against which artifact, and what was
  observed (verification-protocol §§ Per-unit real-artifact gate, Evidence
  location rule).
- Options: the concrete choices (e.g. accept grey-area result / land scoped fix
  / mark `fail` + `blocked` downstream).
- Recommended default: the orchestrator's recommendation with reasoning.
- Consequences: what each option does to the verdict rollup, downstream
  `blocked` set, and tracking rows (subtask-verdict-schemas § 4).

Timeout behavior: a HITL timeout is a safe no-op. The unit keeps its last
verdict (no silent `pass`; bare success strings are rejected at the wrapper
boundary — subtask-verdict-schemas § 2), work is kept, never re-run or dropped
(§ 4), and the question is re-askable under a resume key
(`run-id` + `phase-id` + `subtask-id` + attempt).

Correlation: every HITL question and every response carries the full
correlation-id set — `run-id`, `phase-id`, `subtask-id` (the workpool item
key), `workbook-id`, `linear-sub-issue-key` — propagated through logs,
verdicts, tracking rows, and PR bodies so Main-agent verification at join can
match each yield to its plan entry, its evidence, and its Sub-Issue
(subtask-verdict-schemas § 3; record fields in § 1; evidence rule in § 2).

Ask form (keyboard-operable, plain semantic HTML, labels, no custom widgets):

```html
<form method="post" action="/hitl/answer">
  <fieldset>
    <legend>HITL decision: &lt;phase-id&gt; / &lt;subtask-id&gt;</legend>
    <p>Context: &lt;what ran, at which head, observed result, evidence pointer&gt;</p>
    <p>Correlation: run &lt;run-id&gt;, workbook &lt;workbook-id&gt;,
      Linear &lt;linear-sub-issue-key&gt;, workpool item &lt;subtask-id&gt;</p>
    <label for="hitl-option">Option (recommended default preselected)</label>
    <select id="hitl-option" name="option">
      <option value="accept" selected>Accept (recommended): &lt;reason&gt;</option>
      <option value="fix">Scoped fix at point of failure</option>
      <option value="fail">Mark fail, block downstream</option>
    </select>
    <label for="hitl-note">Note (optional)</label>
    <input id="hitl-note" name="note" type="text" autocomplete="off" />
    <button type="submit">Submit decision</button>
  </fieldset>
</form>
```

Native `<select>`, `<input>`, and `<button>` keep the form operable by keyboard
(Tab / Enter / arrows) with no custom widgets and no JavaScript required.

## 3. Merge gating

- PR-only: changes land via PR; branch-per-subagent plus single-writer
  aggregation — each domain worker edits only its own branch, only the
  orchestrator writes the aggregated state (subtask-verdict-schemas § 5), so the
  join sees one ordered evidence trail (subtask-verdict-schemas § 4; each unit
  yielded separately — verification-protocol § Verifiable-unit sequencing).
- Muse 5/5 + green CI: merge requires a clean review verdict and green CI.
  Review/CI unavailable blocks merge only (see matrix row 2); the gate stays red
  and the skipped check is recorded with cause in `unresolved-items`
  (subtask-verdict-schemas § 2).
- Never overridable (HITL q4 settled 2026-12-10): no HITL answer, human or
  agent, can waive the PR-only / 5-of-5 / green-CI gate. HITL decides
  grey-area acceptance of a unit's verdict (q1 retry-then-decide path —
  verification-protocol § Retry-then-decide rule); it never marks a unit
  complete without real-artifact evidence (§ Per-unit real-artifact gate,
  § Evidence location rule).
- Dated deviation (2026-12-10, milestone v2 "Core Quality"): for the v2
  PR to `main`, Greptile + Muse review are skipped per explicit user HITL
  (precedent: PRs #4–#7) and the extended foundation CI is the merge gate.
  This is a recorded, scoped deviation — not a waiver of the q4 rule above,
  which remains the standing gate; no Muse 5/5 is claimed for v2.
- Findings route to fix work + re-review: a `fail` verdict records its
  unresolved items; the fix lands at the point of failure as its own unit with
  its own check, then re-review — never folded into a later unit
  (verification-protocol § Verifiable-unit sequencing; subtask-verdict-schemas
  §§ 1, 2, 4).

## 4. Validation rules

- Validate command inputs: every check states what was run, at which head, and
  what was observed; confirm the check ran at this head, against this artifact,
  before concluding anything (verification-protocol §§ Per-unit real-artifact
  gate, Evidence location rule).
- Validate subtask payloads: the wrapper accepts only a strict verdict object
  with all of `status` (`pass`/`fail`, no other value), `checks-run`,
  `file-refs` (may be empty with reason), `test-refs` (may be empty with
  reason), `workbook-id`, `unresolved-items`; bare success strings are rejected
  at the wrapper boundary (subtask-verdict-schemas § 2). Record fields
  (`phase-id`, `subtask-id`, `prompt-pointer`, `domain-agent-id`, `depends-on`,
  `timeout`, `retry-budget`, `idempotency-key`) are required per § 1, and a
  subtask runs only after every `depends-on` entry has a `pass` verdict.
- Validate workbook ids against the catalog: `workbook-id` in every verdict
  must resolve to a known workbook owning the phase (correlation set —
  subtask-verdict-schemas § 3; record — § 1); unknown ids fail validation at the
  boundary like any malformed verdict (§ 2).
- Pin upstream refs to SHAs: evidence must name the head/commit each check ran
  against (verification-protocol § Evidence location rule; subtask-verdict-schemas
  § 2 `checks-run`: command or script, head/commit, observed result). Floating
  refs (branch names, `latest`) are not evidence.
- Validate HITL responses: a response is accepted only with the full
  correlation-id set (§ 3), a resume key (`run-id` + `phase-id` + `subtask-id` +
  attempt), and one of the offered options; anything else is rejected and the
  unit keeps its last verdict (safe no-op timeout rule, § 2 above).
- Secrets redacted from logs, PRs, and tracking: workers include the full
  correlation set in every log line prefix and verdict, and the orchestrator
  copies it into tracking rows and PR bodies (subtask-verdict-schemas § 3) —
  correlation ids and evidence pointers only, never secret values. Short proof
  inline, long proof by pointer (verification-protocol § Evidence location
  rule); no credential material in either place.
- Least-privilege tokens: each domain worker acts under its own
  `domain-agent-id` on its own branch (subtask-verdict-schemas §§ 1, 5);
  only the orchestrator writes aggregated state (§ 5). No worker inherits
  broader write scope than its unit needs.
- No arbitrary shell from model output: the only executed commands are the
  unit's declared checks against the real artifact, recorded in `checks-run`
  with head/commit and observed result (verification-protocol § Per-unit
  real-artifact gate; subtask-verdict-schemas § 2). Model-proposed commands
  outside the verdict's checks are not run; transient retries reuse the same
  subtask under its `idempotency-key` with exponential backoff (§ 4), never as
  a novel shell string.
