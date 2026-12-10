# Phase 6: Planning truth + tracking — CONTEXT

Goal: ROADMAP and STATE tell the truth about v1 close-out and v2 scope, and
Linear + Notion mirror it.

## Constraints

- New v2 phases 6–9 only; do not re-execute landed v1 phases 1–5 (PRs #1–#7).
- Tracker writes are dedupe-first and idempotent via stable keys.
- No fabricated IDs/URLs: a failed tracker write is recorded verbatim in
  STATE.md Unresolved items.
- This repo only; `gsd-core/` and `plugins/` are read-only submodules.
- No new subagents; one `/gsd-poteto` command, no new user syntax.

## Acceptance

1. ROADMAP.md carries `## Milestone v2: Core Quality` with phases 6–9;
   STATE.md header shows branch `feat/core-quality-v2`, v1 COMPLETE with
   PRs #1–#7 (incl. #4–#7 @ `f9287d5`), v2 IN PROGRESS.
2. `roadmap.analyze` (or file inspection) reflects phase dirs `06-`…`09-`
   (8 files: CONTEXT.md + SUMMARY.md per phase).
3. Exactly one Linear parent + 4 sub-issues exist (or are reused if
   pre-existing): parent `[Core Quality v2] Enterprise-ready gates, tests,
   cross-project wiring` (team SPE, project P-SPE-17); subs `[v2-p6]`,
   `[v2-p7]`, `[v2-p8]`, `[v2-p9]` with Given/When/Then acceptance inline.
   IDs/URLs recorded in STATE.md Tracking.
4. Notion page `gsd-pstack Core Quality v2` (existing milestone page updated,
   else a new draft page) shows the v2 phase table + Linear links; URL
   recorded in STATE.md Tracking.
