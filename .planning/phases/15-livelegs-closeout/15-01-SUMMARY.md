---
phase: "15"
plan: "01"
status: executed-locally; merge = this phase PR (Refs SPE-47946)
---

# Phase 15: Live-leg closure + quality hardening — SUMMARY

## Landed enhancements (E-L1, E-L2, E-Q1, E-P7, E-P8, E-P9)

- `ui_capture.py` (E-L1 host driver + E-L2 workbook leg): labelled
  host driver, not stdlib-canonical. Absent/mismatched browser =>
  exit 2 + `INCONCLUSIVE` record, never a pass. Live logic
  probe-proved on this host against chromium-1200 (PNG 42,591 B,
  ARIA snapshot, controls extracted; throwaway probe deleted);
  default Playwright launch expects chromium-1234 (not downloaded)
  so the unforced run honestly refuses — live leg is
  provision-dependent, CI proves unit + refusal paths (1 live
  test skipped here, by design).
- `ui-review-workbook.md`: 6-pillar record; grade without capture
  pointer normalised to `INCONCLUSIVE` by the record builder.
- E-Q1: `tests/` added to `SECRET_SCOPE_DIRS` + tests-scoped
  self-test seed (values never printed); BAR B6 row corrected to
  match §1. Probe: no current `tests/` fixture trips the patterns.
- `thermo-review` (`thermo_slots.py`, ww-task): 3-rubric slot plan;
  missing scope fails closed.
- `continual-learning-bridge` (`continual_learning.py`, learn-close
  leg): patch-plan only, idempotent, fail-closed anchors.
- `canvas-packet` (`canvas_packet.py`, host-conditional):
  packet validator/normaliser; dangling-ref + duplicate-surface
  findings (live duplicate-surface fires on the real tree).

Honest non-closures preserved: `statechart-verify` stays
refuse-when-absent (E-L3), swarm/gsd-core runner kinds stay
host-conditional (E-L4), ui grading stays agent-conditional.

## Integration

Registry 40 → 42 tools (thermo-review, canvas-packet rows;
ui-contract/ui-review-loop/learn-close legs); CI self-tests for
4 scripts; count pins updated. Submodules untouched.

## Milestone v4 audit (criteria → evidence)

| ROADMAP v4 criterion | Evidence |
|---|---|
| P12.1 HITL in STATE decisions 21-22 | STATE.md Milestone v4 section (PR #22 merged) |
| P12.2 candidate evidence filed | `.planning/audit/v4-candidates-*.md` 428+349+293 lines |
| P12.3 CONTEXT+PLAN 12-15, gates green | phase dirs; 334-test local run at P12 |
| P13.1-3 E-G1..G7 + registry + tests green | 449 tests OK at P13 join; catalog exit 0 |
| P14.1-3 E-P1..P6/P11 + live scans | 559 tests OK; harness/schema live output in 14-SUMMARY |
| P15.1 ui capture honest | probe PNG evidence above; refusal exit 2 |
| P15.2 ui-review artefacts leg | registry leg; workbook builder tests |
| P15.3 B6 tests scope | `quality_gate secrets` OK + seeded drill |
| P15.4 thermo/continual/canvas | 624 tests OK (1 live skip) |
| 20 enhancements merged | PR #22 merged; P13 PR #23 open; P14/P15 branches committed — merges pending Muse quota reset 2026-12-14T00:00Z (see below), NOT claimed here |

## Verification (local, pre-PR)

- `python3 -m unittest discover -s tests` — 624 tests OK (skipped=1 live UI).
- `catalog_lint.py` — exit 0 (registry 42 tools).
- `--self-test` green: thermo_slots, continual_learning,
  canvas_packet, ui_capture, quality_gate; `secrets`/`yaml`/`links` OK.

## Blocker (external, evidence-attached)

Muse review legs failed 2026-12-13 with subscription quota 429
(reset 2026-12-14T00:00:00Z) and fallback E2BIG errors — see PR #23
run 49073881461 log. Per decision 7 (no waiver), merges wait for
quota reset; re-dispatch `muse-review.yml` per PR then. Rollback:
revert phase PRs; registry returns 42 → 28 stepwise.
