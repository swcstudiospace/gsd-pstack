# Phase 25: Muse provider spec — PLAN

Goal: add the Muse APP (`muse.ai` consumer assistant; NOT the
Meta Model API, NOT the Muse plan) as an Omp provider on
`feat/muse-provider-spec` off `main` @ `46e176b`, under the
HITL-locked decisions in `REQUIREMENTS.md` (same directory):
`auth=stored_login` (Omp AuthStorage only, never committed),
`models=one` (display `Muse Wonder Full`; wire id UNKNOWN until
capture), `scope=chat_only` (never invoke Muse app
tools/actions), `tests=mocked_plus_optin_live`, and
`landing=per_phase_prs` (each PR at Muse 5/5 + green
`foundation`). Tracking: Linear `SPE-48909` (parent),
`SPE-48910`–`SPE-48913` (subs); Notion page (v6 style).

Observed-evidence constraint (full block in `REQUIREMENTS.md`):
public bundles expose no chat protocol and capture is BLOCKED on
the commissioning host (browser relay not connected — no native
host; managed Chrome missing X server / `$DISPLAY`). No endpoint,
frame shape, or wire model id may be invented; phase 26 stays
BLOCKED until a user-performed capture lands.

## Phased DAG

```
25 spec (this PR) ──► 26 capture + protocol freeze ──► 27 extension + mocked tests ──► 28 install/docs/smoke + closeout
   REQUIREMENTS+PLAN     PROTOCOL.md + fixtures/          muse-app/ + node/Python tests     docs + opt-in smoke + audit
                         ▲ BLOCKED until user capture
```

Every edge is strictly B-after-A: a phase starts only when its
predecessor phase's PR has merged to `main` at Muse 5/5 +
green `foundation` (`REQUIREMENTS.md` AC-GATE-3). The 26→27 edge
carries the load-bearing dependency: **phase 27's transport and
stream mapping consume ONLY the merged phase-26 `PROTOCOL.md`
freeze and its `fixtures/` shapes** — no mapping may be written
against an unmerged draft, a bundle scrape, or analogy with
another provider. If phase 26 cannot complete (no capture), 27
may land only its freeze-independent parts (registration shape,
auth seam, mocked-transport harness over explicitly-placeholder
fixture shapes marked UNFROZEN) with the live transport reporting
unavailable — and must be reported as such, never as a working
provider.

## Phase 25 — Spec (this phase)

- Owner: A02 (requirements) + A03 (architecture; this
  `REQUIREMENTS.md`/`PLAN.md`, C4 + layering fitness recorded in
  `REQUIREMENTS.md` §Architecture).
- Scope (write): `.planning/phases/25-muse-provider/REQUIREMENTS.md`,
  `PLAN.md` only.
- Exit: AC-CAPTURE-1, AC-PROTO-1..2, AC-AUTH-1..2, AC-TEST-1..2,
  AC-SMOKE-1, AC-GATE-1..3 written as machine-checkable criteria;
  frozen file layout + error-mapping tables present; phase 26
  named BLOCKED; no endpoint invented; no gate/live pass claimed.

## Phase 26 — Capture + protocol freeze (BLOCKED until user capture)

- Blocker: needs a user-performed capture of an authenticated
  `muse.ai` chat session (host capture legs unavailable:
  relay not connected, no native host; managed Chrome has no
  X server / `$DISPLAY`). No agent work unblocks this; it is not
  schedulable until the capture artifact exists.

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 26-CAP | User (capture) → A03 (freeze authoring) | `omp-plugin/providers/muse-app/fixtures/` (redacted frame skeletons only), `omp-plugin/providers/muse-app/PROTOCOL.md` |
| 26-REV | A10 (secrets/redaction review) + A09 | read-only: confirm no cookie/token/PII survives redaction; every frozen fact cites a fixture (AC-CAPTURE-1) |

- Entry: phase 25 merged AND redacted capture supplied.
- Exit: AC-CAPTURE-1 proven — `PROTOCOL.md` freezes only
  observed endpoints/frames/wire model id with per-claim fixture
  citations, UNKNOWN where unobserved; secrets scan clean;
  Muse 5/5 + green `foundation` (AC-GATE-1/3).

## Phase 27 — Extension + mocked tests

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 27-EXT | A05 | `omp-plugin/providers/muse-app/index.ts`, `stream-map.ts`, `transport.ts`, `auth.ts` (consumes merged 26 `PROTOCOL.md` + `fixtures/` read-only) |
| 27-MOCK | A05 (parallel with 27-EXT against the freeze) | `omp-plugin/providers/muse-app/mock-transport.ts` |
| 27-NODE | A08 | `omp-plugin/providers/muse-app/*.test.ts` (`node --test`, mocked transport only) |
| 27-PY | A08 | `tests/test_muse_provider_conformance.py` |
| 27-CI | A11 | `.github/workflows/ci.yml` node self-test step (if added) — mocked only, never the smoke flag |
| 27-GATE | A08/A09/A10 | read-only review; no product writes |

- Entry: phase 26 merged (the `PROTOCOL.md` freeze is the input
  contract for `stream-map.ts`/`transport.ts`; fixture shapes are
  the input contract for `mock-transport.ts` and 27-NODE).
- Exit: AC-PROTO-1..2, AC-AUTH-1..2, AC-TEST-1..2 proven;
  AC-GATE-1/2 green with zero live calls in CI; Muse 5/5.

## Phase 28 — Install / docs / smoke + closeout

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 28-SMOKE | A05 | `omp-plugin/providers/muse-app/smoke.ts` (opt-in env flag; honest `unavailable` non-pass when preconditions absent) |
| 28-DOCS | A15 | `omp-plugin/docs/` muse install/`/login`/smoke pages + rows |
| 28-AUDIT | A01/A08 | `.planning/phases/25-muse-provider/` AC→evidence audit mapping; milestone closeout lines |

- Entry: phase 27 merged.
- Exit: AC-SMOKE-1 proven for the flag-absent/logged-out legs
  (live leg recorded only if a user actually ran it with a
  stored login — otherwise honestly `unavailable`); every AC-*
  mapped to observed evidence or an honest BLOCKED/`unavailable`
  record, zero unmapped; Muse 5/5 + green `foundation`.

## Parallelization & dependency notes

- **26 is a hard gate, not a lane.** Nothing in 27's mapping or
  transport may start from guesses while 26 is BLOCKED; the only
  early 27 work allowed is freeze-independent scaffolding whose
  live paths report unavailable (see DAG note). Reporting 27 as
  a working provider before a merged freeze violates
  AC-CAPTURE-1 and the honesty rules.
- **Within 27, EXT/MOCK/NODE/PY are file-disjoint and parallel**
  because the merged freeze fixes both contracts up front:
  `PROTOCOL.md` frame shapes pin `stream-map.ts`, and
  `fixtures/` shapes pin `mock-transport.ts` + the node tests
  (pure functions over fixture inputs, no shared mutable state).
  The Python conformance lane pins paths/secrets/no-live-calls
  over the same tree read-only.
- **Auth is a seam, not a store.** `auth.ts` writes only through
  Omp AuthStorage (`registerOAuthProvider`/`oauth`); no lane may
  introduce a repo-side credential file, env-file, or fixture
  carrying session material (AC-AUTH-1, 26-REV re-checks at 27).
- **CI never goes live.** The node step (27-CI, AC-GATE-2) runs
  the mocked suite only; the smoke flag is never set in CI and
  the live transport is unreachable from every CI path
  (AC-TEST-2 pins this statically).
- **Rework cap:** a lane failing its own tests reworks inside
  its file scope; a freeze-shape defect found at join is amended
  in `REQUIREMENTS.md`/`PROTOCOL.md` under the same IDs with a
  HITL note (IDs/names never renumbered), then the lane re-runs
  — no silent scope change, and never a second model row or an
  app-action frame sneaking in (AC-PROTO-1/2).
