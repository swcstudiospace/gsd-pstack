# Phase 11: Restored-tools verification — SUMMARY

Status: **DONE** — probe run against current main (`582c115`, PR #18
merged) with all 7 restored tools passing both gate directions.

## Acceptance checklist

- [x] Legs derived per restored tool via the single derivation
      (`verdict_gate.entry_workbooks`)
- [x] Every path leg resolves to a real file; discovery exit 0 for
      lifecycle, workbook-select, verify-forge, plugin-review
- [x] Passing probe completes to `done` for all 7; failing probe
      blocked (`VerdictError`, record untouched) for all 7
- [x] Evidence filed in 11-VERIFICATION.md

## Evidence at completion

- Operator probe (record-store lane, real registry, temp runs dir):
  `PROBE RESULT: ALL OK`, exit 0 — full per-tool output in
  11-VERIFICATION.md.
- Standing CI evidence: the conformance suite exercises the same
  per-entry gating in both lanes for all 28 entries on every
  `foundation` run (green on main, run 48633415253 at `7bdf325` and
  on the PR #18 head, run 48659758295).
