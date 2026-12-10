# Phase 7: Enterprise CI gates vs BAR — CONTEXT

Goal: The `foundation` CI gate enforces the enterprise bar, proven by
seeded-failure drills.

## Constraints

- Smallest change; deletion before addition; prove against the real artifact.
- Extended `foundation` CI is the v2 merge gate (Greptile+Muse skipped per
  user directive / PRs #4–#7 precedent; never claim Muse 5/5).
- Seed failures only in drills/fixtures — never commit a real secret or a
  permanently broken workflow/link as the landed state.
- Deterministic, stdlib-only where Python; no network installs; no secrets.
- This repo only; `gsd-core/` and `plugins/` are read-only submodules.

## Acceptance

1. `foundation` enforces YAML parse on every workflow file; a seeded invalid
   YAML drill fails it (exit code recorded).
2. `foundation` runs a secret scan; a seeded secret drill fails it (exit
   code recorded; no real secret committed).
3. `foundation` checks links in all markdown; a seeded broken-link drill
   fails it (exit code recorded).
4. All seeded-failure drills recorded as evidence in this phase's SUMMARY.
