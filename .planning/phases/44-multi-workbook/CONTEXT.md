# Phase 44 — Multi-workbook units: binding and join

## Why (owner decision)
The closeout audit found that "a subcommand running several workbooks" (5 subagents -> 5 subcommands -> up to 5
workbooks each) is not expressible: a fan-out unit binds exactly ONE workbook (v8 decision) and no registry tool
declares more than one playbook leg. The owner chose **Build it** (HITL, this session). This changes the v8
one-workbook-per-unit contract; the trust contracts below are preserved, not relaxed.

## Preserved invariants (do not weaken)
- Exactly ONE workbook's steps, copied verbatim, per assignment brief (a unit with K workbooks gets K briefs).
- Kickoff line-1 contract unchanged.
- One recorded run per unit (record-before-work via `runner.dispatch`); run records and the single-writer
  state machine are untouched; one verdict per unit, validated by `runner.validate_verdict`.
- Verification is ONLY by re-executing ORCHESTRATOR-supplied predicates from the trusted manifest, never the
  verdict author's command; a unit without predicates is refused; refusal leaves the run record untouched;
  terminal runs are final and re-join is idempotent (no predicate re-execution).
- Same-tool collision rules unchanged (one unit per tool per fan-out).
- Single-workbook units are BYTE-IDENTICAL to today (manifest fields, brief and kickoff text, join output).

## Locked scope
- Phase 44: binding, briefs, manifest, `verify` shape, join (fanout_dispatch.py), registry duplicate rule.
- Phase 45: events/reducer/run-tree/trace observability and the end-to-end 5x5 proof.
- NOT in scope: new real workbooks or editing real `tools.json` entries (capability is proven with fixture
  registries; adding real multi-leg tools is an owner data change). No new dependency.

## Assumptions (recorded)
- Workbooks of one unit are run by the unit's single worker in declared order; the dispatcher does not spawn.
- Join evaluates every predicate (no short-circuit) so per-workbook outcomes are fully reported; the unit
  completes only if all pass.
