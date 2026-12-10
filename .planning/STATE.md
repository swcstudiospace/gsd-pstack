# STATE — gsd-poteto

- Milestone: v1 gsd-poteto
- Session anchor: gsd-poteto-w1b
- Status: **COMPLETE — all 5 phases landed, close-out recorded**
- Branch: feat/suite-wave2 (this work); `main` protected (PR-only, see below)

## Phase completion (all 5, with evidence)

| Phase | Commit | PR | Status |
|---|---|---|---|
| Phase 1: Repo foundation (submodule layout, installer entry points) | `7a9ddc0` Initial Commit: gsd-pstack with submodules + /gsd-poteto Omp plugin | — (initial commit) | DONE |
| Phases 2–4: Poteto command + Omp adaptation + Trackers (waves 2–4 glue, validator, schemas, robustness docs) | `ccdb9a1` feat(poteto): waves 2-4 glue, validator, schemas, robustness docs | #1 (feat/graph-waves-2) | MERGED 2026-12-10 |
| Phase 5a: Gates + landing, open-source hygiene pack | `b08a9f9` feat(repo): open-source hygiene pack | #2 (feat/open-source-hygiene) | MERGED 2026-12-10 |
| Suite wave-2: cross-compatible command suite (ralph-exec, ralph-debug, ci-ship, review-fix) + agent-autonomous routing | `e8079ef` feat(suite): cross-compatible command suite with agent-autonomous routing | #3 (feat/command-suite) | MERGED 2026-12-10 |

Phase 5 gate evidence: required checks green before each merge
(`foundation`, `Ultrathink Muse Review`); Muse review rounds addressed
in-branch (round-1: installer fail-closed guard, submodule fail-closed
validation, review-workflow hardening; round-2: present-but-empty submodule
dirs fail).

## Suite wave-2 additions (this branch)

- `omp-plugin/docs/command-suite.md` (new, ~194 lines): four entries —
  ralph-exec, ralph-debug, ci-ship, review-fix — with trigger task-shapes,
  exact upstream couplings, Omp-adapted steps, done-checks, isolation notes.
- `omp-plugin/skills/gsd-poteto/SKILL.md` (+15 lines): `Suite selection
  (agent-autonomous)` table; no new user syntax.
- `docs/suite/AUDIT.md` (new): keep/merge/rename/deprecate source of truth;
  all GSD-Core families and plugin families KEEP; no renames, no deprecations;
  9 coupled-command paths verified (brief said 8; all 9 listed, none omitted);
  thermo-nuclear mirror call-out recorded as upstream decision.
- `docs/suite/SYNTHESIS.md` (new): per-wave build record, REFUTE resolutions,
  Wave-3 drill results, deviations, q1–q4 resolutions.

## Branch protection (enforced on `main`, via API)

- PR-only landing: direct pushes blocked.
- Required status checks: `foundation` + `Ultrathink Muse Review`.
- Reviews: PR review requirement active.
- `enforce_admins`: **enabled** — admins cannot bypass.
- Verified live via `gh api .../branches/main/protection`.

## Decisions log

1. Submodules + bump-bot: gsd-core and plugins stay as git submodules; updates
   flow via automated bump-bot (gh-native `submodule-bump.yml` workflow)
   rather than vendored copies.
2. Repo + installer: gsd-pstack owns the repo skeleton and installer entry
   points; core install logic is not duplicated here.
3. Adapter, no fork: omp-plugin adapts behavior through a thin adapter layer;
   no fork of gsd-core or plugins. Upstream is read-only; the merge-or-keep
   on the thermo-nuclear mirror pair resolved as KEEP with canonicalization
   recorded as an upstream decision.
4. New Linear project: milestone tracked in a new Linear project (P-SPE-17,
   graph rows SPE-46719..25, in-place stable-key updates, zero duplicates)
   with Notion milestone/task/step rows mirroring status.
5. Direct initial push: the initial milestone work landed with a direct push;
   all subsequent work lands via PRs (protection now forbids anything else).
6. Agent-autonomous routing (explicit user decision): suite entries take no
   new user syntax — workers match task shape to entry inside the run
   (`ralph-exec` / `ralph-debug` / `ci-ship` / `review-fix` / fallback).
   Rejected alternative: plan subcommands.
7. Strict 5/5, no override (q4): merge gate is PR + Muse 5/5 + green CI,
   never overridable.
8. Linear-wins (q3): live Linear/Notion writes are the tracking source of
   truth; the local-only outbox alternative was rejected (would manufacture
   sync debt). Idempotency via stable keys.
9. Keep-with-aliases: a renamed command keeps its old name as a working alias
   for two milestones; no-unmapped-renames (every rename records old→new).
10. Execute-fix via ralph (user ralph-exec choice): failing phase work units
    route to ralph-exec coupling `execute-phase`; the audit-fix-command
    alternative was rejected per the user's explicit ralph-exec decision.
11. TS-deviation rationale: no TypeScript in this repo (no `package.json`, no
    TS toolchain, no test runner) — Omp skills are markdown + bash, so the
    planned `src/*.ts` became `omp-plugin/skills/*/`, `omp-plugin/docs/*`
    (markdown) + `scripts/*.sh` (bash). Inventing a TS package would add an
    unmaintained toolchain for zero runtime benefit.
