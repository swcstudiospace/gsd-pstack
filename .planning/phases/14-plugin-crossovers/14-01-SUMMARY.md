---
phase: "14"
plan: "01"
status: executed-locally; merge = this phase PR (Refs SPE-47945)
---

# Phase 14: Plugin crossovers — SUMMARY

## Landed enhancements (E-P1..E-P6, E-P11)

- `cursor-sdk-scan` (`cursor_sdk_scan.py`, covered): read-only
  AST-lite scan gated on real `@cursor/sdk` imports; 4 finding ids.
- `harness-drift` (`harness_drift.py`, covered): source↔mirror
  inventory diff; live run: 62 vs 62 files, 23 changed, 0 only-in-*.
- `cli-agent-lint` (`cli_agent_lint.py`, covered): help-text shape
  lint; self-hosting over this repo's scripts, zero blockers.
- `teamkit-gates` (`teamkit_gates.py`, host-conditional): deslop
  warn-only markers, compiler CI-shape walker, verify_this gate.
- `pstack-recall-packet` (`memory_bridge.py --capsule`): capsule +
  learnings JSON; dangling refs fail closed, unverified marking.
  Principle grounding table in `verification-protocol.md`
  (24 leaves: 7 mapped, 17 listed unmapped).
- `advisor-consult` (`advisor_packet.py`, host-conditional):
  briefing assembly; dangling ref => verdict null, never fabricated.
- `plugin-schema-check` leg (`plugin_schema_check.py`): structural
  validation vs `plugins/schemas/*.json`; live scan 24 manifests
  (20 valid, 4 invalid solely `$schema` additional-property).
  Leg lives in `plugin-review` done_check prose — artefacts stay
  workbook-only per v3 decision 19 pin (corrective lane).

## Integration

Registry 35 → 40 tools (5 new rows + 3 legs); CI self-tests for
6 scripts; count pins updated. `plugins/` untouched (read-only).

## Verification (local, pre-PR)

- `python3 -m unittest discover -s tests` — 559 tests OK.
- `catalog_lint.py` — exit 0 (trio 22; TS parity 24; registry 40).
- `--self-test` green: 6 new scripts + memory_bridge.

## Confidence / rollback

Rubric scored in PR body from CI + Muse evidence; no 5/5 claimed
locally. Rollback: revert phase PR (registry back to 35).
