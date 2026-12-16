# Phase 50 — workflow-stack as a first-class suite-router entry

Motivation: v11 added `workflow-stack` as a registered tool with `suite_entry: null`
(explicit first token + declared cues only). v11 audit gap 3 records that it is not
selectable by natural phrasing through the suite router. This phase closes that gap:
`workflow-stack` becomes a coupled suite entry in `suite_route.py`, the TS twin,
`command-suite.md`, `SKILL.md`, and the registry's `suite_entry` field.

Decisions:
- Patterns avoid a bare `\bstack\b` (the `PR checks are red inside the ship flow, land the stack`
  fixture must stay `ci-ship`). Stack ids get weight 6 so `plan-build-ship` / `debug-to-proof`
  beat `ci-ship`/`ralph-debug` by >= 2.
- `PRIORITY` keeps `ralph-milestone` first and `fallback` last; `workflow-stack` sits after
  `author-skill`, before `lifecycle`.
- Registry count stays 79; router entry count grows 33 -> 34 (32 coupled + lifecycle + fallback).
