# Phase 41 — Near-miss first-token warning: CONTEXT

## Goal
Close the v9 owner decision "silent fallback / prefix matching follows
warn-then-error" (gap recorded in `.planning/phases/40-closeout/AUDIT.md`).
When the first token of a `/gsd-poteto` prompt looks like an attempt to name a
registered subcommand but is not one (`ci-ships`, `ci_ship`, `/refactr`,
`ci-sh`), routing continues exactly as before but the operator is WARNED with
suggestions. `--strict-first-token` turns the warning into a usage error
(the "then error" step) without recording a run.

## Decisions
- Owner (2026-12-16): Option A, add the warning as phase 41 and merge.
- Warn by default; error only under an explicit flag. Mode/tool selection,
  scores, exit codes, run records and the selection log are UNCHANGED (the log
  writer `suite_route.append_selection_log` is the sole writer and emits a fixed
  15-key shape, so warnings live in the selection payload and on stderr only).
- Conservative trigger: free text must never warn. Only a first token that is
  name-shaped (separator-joined slug with >= 2 parts, or any slug after a
  leading `/`) and is a separator variant, a proper prefix (>= 4 chars), or a
  close typo (difflib ratio >= 0.8) of a registered name.

## Poteto principles applied
- Data shape first: `near_miss()` result and the `selection.warnings` field are
  fixed in PLAN.md before code.
- Smallest change: `select_tool` is wrapped, not rewritten; the existing body is
  untouched so the frozen selection corpus cannot move.
- Deletion before addition: no log-schema change, no registry change, no new
  dependency (stdlib `difflib`).
- Prove against the real artifact: the real 78-tool registry and the frozen
  corpus prompts are the false-positive guard.

## Out of scope
- Changing the default to strict; changing `fanout_dispatch` (it keeps the
  default non-strict path); the selection-log schema.
