# Phase 12: Milestone v4 commissioning — CONTEXT

Milestone: v4 GSD-Core/Cursor crossover expansion (phases 12-15).

v1-v3 and the SPE-47118 programme are complete on `main` @ `8f98e5b`
(PR #21); no outstanding phase exists to execute. The 2026-12-13 brief
therefore commissions a new milestone: 20 core-workflow enhancements
crossing over GSD-Core skills and Cursor plugins, at production-grade
quality, landed one PR per phase to `main`.

HITL decisions (2026-12-13, binding; STATE decisions 21-22): scope =
20 enhancements; merge gate = Muse 5/5 + green `foundation` (decision
7 restored, no waiver); PR granularity = one PR per phase; merge
authority = autonomous on green+5/5, HITL only on red/at cap.
Tracking = the existing Ultrathink graph rows (Linear SPE-47941..
SPE-47947 + 49 sub-issues; Notion task
https://app.notion.com/p/435bc1a0c7ae8135ab3ce811cbd86bf1?pvs=204) —
no new Linear rows are created by this milestone (ultrathink-sync owns
row updates).

Ground truth for selection (three read-only ranking lanes, filed under
`.planning/audit/v4-candidates-*.md`): 73 on-disk `gsd-core` skills
(COVERED 22 / PARTIAL 11 / ABSENT 40), 18 first-party `plugins/`
surfaces, and the 3 not-fully-live registry legs probed on this host
(Chrome 153 + Playwright 1.62 present; TLC/Lean absent). Pool:
24 justified candidates; 20 selected, 4 deferred with reasons
(STATE decision 22).
