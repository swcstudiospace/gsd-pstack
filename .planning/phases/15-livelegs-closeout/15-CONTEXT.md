# Phase 15: Live-leg closure + quality hardening — CONTEXT

Milestone: v4 GSD-Core/Cursor crossover expansion (phases 12-15).

Closes the host-probed live legs and the remaining plugin candidates
(`.planning/audit/v4-candidates-livelegs.md`,
`.planning/audit/v4-candidates-plugins.md`): `ui_capture.py` harness
(E-L1, ui-contract browser leg; Chrome/Playwright present on this host,
CI proves unit + INCONCLUSIVE refusal only), ui-review-loop workbook
leg reusing the harness (E-L2; grading stays agent-conditional),
BAR B6 secret-scope fix E-Q1 (`tests/` added to `SECRET_SCOPE_DIRS` +
`docs/quality/BAR.md` text), `thermo-review` slot planner (E-P7),
`continual-learning-bridge` (E-P8), `canvas-packet` validator (E-P9).
`statechart-verify` stays refuse-when-absent and swarm/gsd-core runner
kinds stay host-conditional (E-L3/E-L4 verdicts preserved, not faked).
