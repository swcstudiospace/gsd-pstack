# Phase 16: Milestone v5 "Core" — PLAN

Goal (CONTEXT.md): commission milestone v5 "Core" on `main` @
`ad143d7` (v1–v4 COMPLETE, phases 1–15, PRs #1–#50 — not
re-executed) and land phases 17–20 under the locked HITL decisions:
AGPL-3.0-only (Spectrum Web Co, @swcstudiospace); Tornado pinned via
`pyproject.toml` + `requirements.txt` with CI installing it;
substrate legs as real interfaces + local/simulated legs now, live
only when env credentials present, NEVER fake a pass; checkpoint
scope = all projects registered in checkpoint config under ONE
global checkpoint with all-or-none rollback; "Core" display rebrand
user-facing only with repo paths, `/gsd-poteto`, `omp-plugin` paths,
and registry IDs UNCHANGED.

## Phased DAG

```
16 commissioning ──► 17 rebrand/assets/license/docs/installer/CI-deps
                          │
                          ▼
                     18 Tornado skeleton
                          │
                          ▼
                     19 checkpointing model+adapters+ledger
                          │
                          ▼
                     20 gates/PR/merge/audit closeout
```

Every edge is strictly B-after-A: a phase starts only when its
predecessor phase's PR has merged to `main` at Muse 5/5 + green
`foundation` (AC-GATE-2/3/4 in `REQUIREMENTS.md`). Within a phase,
lanes run in parallel only where their file scopes below are
disjoint; shared files (a lane's own registry rows, roots) are
owned by exactly one lane per phase.

## Phase 16 — Commissioning (this phase)

- Owner: A02 (requirements) — this CONTEXT/PLAN/REQUIREMENTS set.
- Scope (write): `.planning/phases/16-core-v5/CONTEXT.md`,
  `.planning/phases/16-core-v5/PLAN.md`,
  `.planning/phases/16-core-v5/REQUIREMENTS.md` only.
- Exit: the three artifacts exist; every HITL decision and every
  checkpoint-manifest field from CONTEXT appears in REQUIREMENTS
  as ≥1 criterion; no live/gate pass claimed.

## Phase 17 — Rebrand / assets / license / docs / installer / CI-deps

Entry: phase 16 merged. Exit criteria: AC-REBRAND-*, AC-LICENSE-*,
AC-CHANGELOG-*, AC-INSTALL-* proven.

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 17-UX | A04 | icon/banner asset files; README display-name/banner placement only |
| 17-DOC | A15 | `README.md`, `CHANGELOG.md`, `docs/**` user-facing pages; holder line text |
| 17-REL | A11 | installer script(s) under `omp-plugin/scripts/`; `.github/workflows/**` pinned-deps install step; `pyproject.toml`/`requirements.txt` pin lines only |
| 17-GATE | A08/A09/A10 | read-only review of 17-UX/17-DOC/17-REL diffs (correctness, standards, security); no product writes |

Dependencies: 17-UX assets land before 17-DOC references them
wiring-wise (DOC-after-UX for the asset paths); 17-REL installer
and CI steps are independent of 17-UX/17-DOC file scopes but the
phase PR merges only when all three lanes' criteria hold.
`gsd-core/` and `plugins/` untouched (AC-GATE-6).

## Phase 18 — Tornado skeleton

Entry: phase 17 merged (pinned Tornado declared + installed by
installer and CI). Exit criteria: AC-APP-1…6 proven.

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 18-BE | A05 | Tornado app package (new app code, e.g. `core_app/**` as already declared in `pyproject.toml` package discovery): app factory, `/health`, `/version`, config surface, graceful shutdown, Core subcommand dispatch |
| 18-DATA | A07 | app config schema/contracts needed by 18-BE (config keys, dispatch request/result shapes); no checkpoint persistence yet |
| 18-GATE | A08/A09/A10 | read-only: tests for health/version/config/shutdown/dispatch probes; review; security pass over config/secret handling |

Dependencies: 18-BE-after-17 (Tornado pin installed); 18-BE
consumes the 18-DATA config/dispatch contracts — contract fields
are named first, then BE implements against them (DATA-before-BE
for the contract, parallel after). A05 owns all app code writes;
A07 owns only the contract/config-schema files; no shared file.

## Phase 19 — Checkpointing: model + adapters + ledger

Entry: phase 18 merged (app + dispatch surface exists to host the
capture trigger/ledger endpoints). Exit criteria: AC-CKPT-1…8
proven against the manifest shape in REQUIREMENTS §F.

Data shape first (CONTEXT, verbatim):

```
CheckpointManifest{
  checkpoint_id,
  created_at,
  trigger_pr{repo, number, sha, url},
  projects[{name, path, head_sha, dirty, session_ids[], manifest_digest}],
  anchors{solana{network: devnet, signature, slot, status: live|simulated}},
  substrate{resource->{digest, status: live|simulated|unavailable}}
}
```

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 19-MODEL | A07 | checkpoint model + manifest schema/validation; per-project manifest builder; checkpoint config reader (registered projects); ledger persistence shape |
| 19-BE | A05 | PR-creation capture trigger + capture orchestration; all-or-none rollback execution; dispatch wiring into the phase 18 app |
| 19-CHAIN | A28 | Solana devnet anchor adapter/interface + simulated leg; honest `live|simulated` recording (CONTEXT decision 3) |
| 19-DATA-ADAPTERS | A07 | Databend/BendSQL adapter + DDL deliverable files |
| 19-STUBS | A05 | TimescaleDB, GreptimeDB, DragonflyDB, Hindsight, LightRAG, Anda/KIP stubs/interfaces + simulated legs (one file/module per leg, no cross-edits) |
| 19-GATE | A08/A09/A10 | read-only: capture/rollback fault-injection tests, manifest schema tests, secret-scan of manifests; review; security pass on credential handling |

Dependencies: 19-MODEL contract before 19-BE/19-CHAIN/19-DATA-
ADAPTERS/19-STUBS implement against it (model-after-18, adapters-
after-model); 19-BE capture-after-model (trigger runs the model
builder); rollback-after-capture in the same lane. Adapters are
parallel to each other (disjoint files) once the model contract is
frozen. No adapter lane marks a leg `live` without credentials
present and observed (AC-CKPT-5/6/7).

## Phase 20 — Gates / PR / merge / audit closeout

Entry: phase 19 merged. Exit criteria: AC-GATE-1…6 proven for the
milestone; the audit mapping (AC-GATE-5) is filed.

| Lane | Owner | Disjoint file scope (write) |
|---|---|---|
| 20-QA | A08 | phase audit/mapping artifacts under `.planning/phases/20-*/` (criterion → evidence), gate-run records; no product-code writes |
| 20-REV | A09 | review verdicts on the phase 17–19 PRs (read-only); findings routed to the owning lane |
| 20-SEC | A10 | security verdicts; secret/credential-handling sign-off (read-only) |
| 20-REL | A12 | per-phase PR → `main` merge sequencing, closeout record; merges only on Muse 5/5 + green `foundation` + unittest green (AC-GATE-4) |

Dependencies: 20 gates run after 19 (this phase audits the merged
17–19 trees); 20-REL merge-after-QA/REV/SEC verdicts per PR;
closeout-after-all-phase-PRs-merged. Per-phase PRs to `main` for
phases 17, 18, 19, 20 each carry their own Muse 5/5 + `foundation`
evidence (AC-GATE-2/3) — phase 20 does not retroactively bless an
unreviewed earlier PR.

## Constraints kept (all phases)

- `gsd-core/` + `plugins/` read-only submodules — never edit/copy.
- "Core" display-only rebrand; repo paths, `/gsd-poteto`,
  `omp-plugin` paths, registry IDs UNCHANGED unless a phase's own
  criteria (18/19 registry rows) explicitly add — never rename.
- Python stdlib-only estate; Tornado only as the pinned phase 18
  dependency (`pyproject.toml` canonical, `requirements.txt` exact
  pin, CI installs it).
- Test command: `python3 -m unittest discover -s tests`.
- NEVER fake a pass: simulated/unavailable/inconclusive is recorded
  honestly for every unrun live leg and unrun gate.
- One PR per phase to `main`, gated on Muse 5/5 + green
  `foundation`; no waiver claimed in any phase record.
