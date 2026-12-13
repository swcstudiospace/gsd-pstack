# Verification protocol (Omp)

Grounding: `plugins/pstack/skills/principle-prove-it-works/SKILL.md` and `plugins/pstack/skills/principle-sequence-verifiable-units/SKILL.md`. Nothing from those files is copied here; this protocol states the Omp-side gates only.

## Per-unit real-artifact gate

Each unit ends in a check against the real artifact: run the changed behavior, read the produced value, or inspect the resulting diff. A passing compile, a file timestamp, a cached log, or a self-report from the editing agent does not pass the gate.

Where the check can be scripted, script it so the reviewer can rerun it. Keep one-time observations in the yield evidence; commit a script only when the trail must stay auditable.

When a check fails, question the observation method before the system: confirm the check ran at this head, against this artifact, before concluding the work is broken.

## Verifiable-unit sequencing

Break multi-step work into the smallest units that each end in a checkable state. One change per unit, then run that unit's check before starting the next. Do not advance past a red unit by folding its fix into a later one; fix at the point of failure.

Order delivery so the sequence proves itself: the failing check first, then the fix; the removal before the reshape; the baseline measurement before the treatment. Each unit is yielded separately so the join can verify in order.

## Evidence location rule

Short proof (command plus result, diff range, measured value) goes inline in the item `yield` data. Long proof (full logs, run histories, wide tables) goes in a file under `.planning/` or `omp-plugin/` scratch space, or in a PR comment, with only the pointer inline. The worker brief (`omp-plugin/skills/gsd-poteto/worker-omp.md`) carries the same rule for PR bodies; this rule covers workpool yields.

A yield without a pointer to real-artifact evidence is incomplete. State what was run, at which head, and what was observed.

## Retry-then-decide rule (HITL q1 settled 2026-12-10)

A verification failure never marks the unit complete immediately. Run one bounded retry with the failure evidence attached, then escalate to HITL grey-area acceptance. Record both verdicts (initial failure plus retry outcome) in STATE.

## State transitions

Empty outstanding set exits success with no workpool, Issue, or PR. Partial completion persists per-phase verdicts and resumes from ROADMAP on rerun. Phase failure stops that line, records error context, and continues independent lines.

## Principle grounding (E-P5)

Each `principle-*` leaf under `plugins/pstack/skills/` (read-only
upstream; leaf names derived from those directory names) is mapped
below to the Omp-side doc or script that enforces it, where one
exists. A leaf with no enforcing Omp doc or script is listed as
unmapped — named as such, never silently passed over.

| Principle leaf | Enforcing doc/script (Omp side) | Status |
|---|---|---|
| `principle-attack-the-premise` | — | unmapped |
| `principle-boundary-discipline` | — | unmapped |
| `principle-build-the-lever` | — | unmapped |
| `principle-encode-lessons-in-structure` | — | unmapped |
| `principle-exhaust-the-design-space` | — | unmapped |
| `principle-experience-first` | — | unmapped |
| `principle-explain-the-number` | — | unmapped |
| `principle-fix-root-causes` | `omp-plugin/docs/command-suite.md` §ralph-debug done-checks (root cause evidenced by a run) | mapped |
| `principle-foundational-thinking` | — | unmapped |
| `principle-guard-the-context-window` | `omp-plugin/skills/gsd-poteto/SKILL.md` (route bulk to workers, keep only summaries in the main thread); `omp-plugin/docs/workbook-routing.md` | mapped |
| `principle-laziness-protocol` | — | unmapped |
| `principle-make-operations-idempotent` | `omp-plugin/docs/subtask-verdict-schemas.md` (idempotency-key per subtask + attempt input hash) | mapped |
| `principle-migrate-callers-then-delete-legacy-apis` | — | unmapped |
| `principle-minimize-reader-load` | — | unmapped |
| `principle-model-the-domain` | — | unmapped |
| `principle-never-block-on-the-human` | `omp-plugin/skills/gsd-poteto/SKILL.md` (never block on a human for reversible work) | mapped |
| `principle-outcome-oriented-execution` | — | unmapped |
| `principle-prove-it-works` | this file, Per-unit real-artifact gate (grounding line above) | mapped |
| `principle-redesign-from-first-principles` | — | unmapped |
| `principle-separate-before-serializing-shared-state` | `.github/workflows/ci.yml` Single-writer scan step (`run_record.py scan`); `omp-plugin/skills/gsd-poteto/SKILL.md` (disjoint blast radii) | mapped |
| `principle-sequence-verifiable-units` | this file, Verifiable-unit sequencing (grounding line above) | mapped |
| `principle-subtract-before-you-add` | — | unmapped |
| `principle-test-behavior-not-implementation` | — | unmapped |
| `principle-type-system-discipline` | — | unmapped |
