# Phase 16: Milestone v5 "Core" — REQUIREMENTS

Machine-checkable acceptance criteria for milestone v5 "Core"
(phases 16–20), commissioned in `CONTEXT.md` on `main` @ `ad143d7`
(v1–v4 COMPLETE, phases 1–15, PRs #1–#50; not re-executed).

Conventions:

- Every criterion is Given/When/Then and names its verification:
  `unittest` (`python3 -m unittest discover -s tests`), a file/grep
  assertion over named paths, a CLI/HTTP probe with an expected
  status or field, or a CI/PR record. A criterion passes only on
  the observed result named in its Then clause.
- "Never fake a pass" (CONTEXT decision 3) applies to every
  substrate and gate criterion: an unrun leg or an unrun gate is
  reported `simulated`/`unavailable`/inconclusive, never passed.
- Phase tags show where each criterion is implemented and proven:
  17 rebrand/assets/license/docs/installer/CI-deps, 18 Tornado
  skeleton, 19 checkpointing, 20 gates/PR/merge/audit closeout.

## A. Core display rebrand + icon/banner (phase 17; CONTEXT decision 5)

- **AC-REBRAND-1** Given the repo root, when `README.md` is read,
  then its user-facing title/introduction presents the display name
  "Core" and no user-facing heading presents a different product
  name as the project name. Verification: file assertion on
  `README.md`.
- **AC-REBRAND-2** Given the repo root, when the rebrand diff is
  inspected, then every changed path is a user-facing surface only
  (README/icon/banner/installer/CHANGELOG/docs) and the diff
  touches no repo path, no `/gsd-poteto` command file, no
  `omp-plugin` path, and no registry ID in
  `omp-plugin/registry/tools.json`. Verification: diff path list
  assertion; registry ID set unchanged from the 42-tool baseline.
- **AC-REBRAND-3** Given the asset inventory, when icon and banner
  assets are listed, then a Core icon asset and a Core banner asset
  exist at the paths named in the phase 17 plan, are non-empty
  files, and are the assets referenced by the README/installer
  surfaces that display them. Verification: file existence +
  non-empty size + reference grep.
- **AC-REBRAND-4** Given a fresh checkout, when the `/gsd-poteto`
  command is invoked by its unchanged name, then it resolves and
  behaves as it did at `ad143d7`. Verification: `unittest` suite
  green with no command-name change; grep finds `/gsd-poteto`
  unchanged in command surfaces.

## B. AGPL-3.0-only holder line (phase 17; CONTEXT decision 1)

- **AC-LICENSE-1** Given `LICENSE`, when its header is read, then
  it is the GNU AGPL-3.0 license text and the license is identified
  as AGPL-3.0-only. Verification: file assertion on `LICENSE`
  lines 1–naming block.
- **AC-LICENSE-2** Given the user-facing surfaces that show a holder
  line (README at minimum), when they are read, then each holder
  line reads exactly
  `Copyright (C) 2026 Spectrum Web Co (@swcstudiospace)` and states
  the license as AGPL-3.0-only. Verification: exact-string grep.
- **AC-LICENSE-3** Given `pyproject.toml`, when its `[project]`
  table is parsed, then `license` is `AGPL-3.0-only` and the author
  holder is `Spectrum Web Co`. Verification: TOML parse assertion
  in `unittest`.

## C. CHANGELOG Unreleased v5 entries (phase 17)

- **AC-CHANGELOG-1** Given `CHANGELOG.md`, when its head section is
  read, then an `## [Unreleased]` section exists above the
  `[1.0.0]` section and contains v5 entries under `### Added` and
  `### Changed`. Verification: heading-order file assertion.
- **AC-CHANGELOG-2** Given the Unreleased section, when its entries
  are read, then they name, at minimum: checkpointing (PR-triggered
  capture, all-or-none rollback), the substrate adapters (Solana
  devnet, Databend/BendSQL, TimescaleDB, GreptimeDB, DragonflyDB,
  Hindsight, LightRAG, Anda/KIP) with the
  real-interfaces/simulated-now/live-only-with-credentials policy,
  the pinned Tornado app, the "Core" display rebrand, the
  AGPL-3.0-only license with Spectrum Web Co (@swcstudiospace)
  holder, and the installer installing pinned dependencies.
  Verification: per-entry substring assertions.

## D. Installer installs pinned Tornado deps (phase 17; CONTEXT decision 2)

- **AC-INSTALL-1** Given `pyproject.toml` and `requirements.txt`,
  when both are parsed, then Tornado is declared in both, the
  `requirements.txt` entry is an exact `==` pin, and that pinned
  version satisfies the range declared in `pyproject.toml`.
  Verification: parse assertion in `unittest`.
- **AC-INSTALL-2** Given a clean environment without Tornado, when
  the installer is run, then it installs the pinned Python
  dependencies from `pyproject.toml`/`requirements.txt` including
  Tornado at the pinned version, and a subsequent
  `python3 -c "import tornado"` succeeds at that version.
  Verification: installer run + import/version probe, recorded in
  phase evidence.
- **AC-INSTALL-3** Given the `foundation` CI workflow, when it is
  read and run, then CI installs the same pinned dependency set
  (same pin source, not a second hard-coded version) before running
  its checks. Verification: workflow file assertion + green
  `foundation` run in phase 20.

## E. Tornado app, fully configured (phase 18; CONTEXT decision 2)

- **AC-APP-1** Given the app started with no required environment,
  when `GET /health` is requested, then the response status is 200
  and the body reports the app as healthy/ready. Verification:
  HTTP probe in `unittest` (Tornado test client or equivalent).
- **AC-APP-2** Given the running app, when `GET /version` is
  requested, then the response status is 200 and the body reports
  the app name "Core" and a version string. Verification: HTTP
  probe in `unittest`.
- **AC-APP-3** Given configuration is supplied only via the
  documented environment/config surface, when the app is started
  with a non-default port (and any other documented setting)
  changed, then it binds the configured value and no config value
  is hard-coded as the only way to run. Verification: probe on the
  configured port; config-surface grep.
- **AC-APP-4** Given a running app with an in-flight request, when
  shutdown is signalled (SIGTERM/SIGINT as documented), then the
  app stops accepting new requests, completes or definitively
  terminates in-flight work, releases its port, and exits with a
  success/clean status within the documented shutdown timeout.
  Verification: signal probe in `unittest`/integration test with
  port-release assertion.
- **AC-APP-5** Given a Core subcommand dispatched through the
  Tornado app's dispatch surface, when an unknown subcommand is
  dispatched, then the response is an explicit error (non-2xx) and
  no subcommand handler runs. Verification: dispatch probe in
  `unittest`.
- **AC-APP-6** Given a registered Core subcommand dispatched through
  the app, when it is invoked with valid input, then its handler
  runs and its result is returned through the dispatch surface;
  the same subcommand remains invokable by its pre-existing CLI
  name/path. Verification: dispatch probe + existing `unittest`
  suites green (no `/gsd-poteto` or `omp-plugin` path change).

## F. Checkpointing (phase 19; CONTEXT decisions 3–4)

Manifest contract (verbatim shape; every field below is required
in every produced manifest):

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

- **AC-CKPT-1** Given a checkpoint config registering N projects,
  when a PR is created (the trigger event), then exactly one global
  checkpoint is captured containing exactly N `projects[]` entries
  — one per registered project, each with `name`, `path`,
  `head_sha`, `dirty`, `session_ids[]`, and `manifest_digest`
  populated from that project's actual state at capture.
  Verification: `unittest` over a fixture config with ≥2 projects;
  per-field assertions (name listed on every entry).
- **AC-CKPT-2** Given a produced manifest, when it is schema-checked,
  then it validates against the shape above: `checkpoint_id` and
  `created_at` present; `trigger_pr{repo, number, sha, url}` all
  present and equal to the triggering PR; `anchors.solana.network`
  is exactly `devnet`; `anchors.solana.status` is `live` or
  `simulated`; every `substrate` entry has `digest` and a `status`
  in {`live`, `simulated`, `unavailable`}. Verification: schema
  assertion in `unittest`; a manifest missing any field fails.
- **AC-CKPT-3** Given a checkpoint over ≥2 projects where one
  project's restore is forced to fail, when rollback runs, then no
  project is left restored (all-or-none): every project is either
  fully restored or the rollback reports failure with all projects
  at their pre-rollback state. Verification: fault-injection
  `unittest` asserting zero partially-restored projects.
- **AC-CKPT-4** Given a checkpoint with all projects restorable,
  when rollback runs, then every manifest project is restored to
  its captured `head_sha`/file state and session set, and the
  rollback result names the `checkpoint_id` it restored.
  Verification: `unittest` round-trip (capture → mutate → rollback
  → assert equality with captured state).
- **AC-CKPT-5** Given no Solana credentials in the environment,
  when the Solana devnet anchor leg runs, then `anchors.solana`
  records `network: devnet` with `status: simulated` and no
  fabricated `signature`/`slot` presented as live; given valid
  devnet credentials, when the leg runs, then a real devnet
  transaction is submitted and `status: live` is recorded only
  with the observed `signature` and `slot`. Verification:
  `unittest` both ways (no-credentials path mandatory; live path
  only when credentials are present in the run environment, and
  recorded as skipped/inconclusive — never passed — when absent).
- **AC-CKPT-6** Given a Databend/BendSQL adapter, when exercised
  through its real interface against the local/simulated leg, then
  checkpoint substrate records are written/read back through the
  adapter and round-trip losslessly, and the mounted DDL (phase 19
  deliverable) creates the schema the adapter requires.
  Verification: `unittest` adapter round-trip + DDL file assertion;
  live Databend claims only with credentials present and observed,
  per AC-CKPT-5's rule.
- **AC-CKPT-7** Given the TimescaleDB, GreptimeDB, DragonflyDB,
  Hindsight, LightRAG, and Anda/KIP legs, when each is exercised
  through its interface with no credentials present, then each
  returns its simulated-leg result and records
  `substrate{<resource>}.status` as `simulated` (or `unavailable`
  if no simulated leg can run) — never `live` — with a `digest` of
  the captured/simulated payload. Verification: `unittest` per
  leg; status-enum assertion per AC-CKPT-2. No criterion in this
  milestone requires a live pass from any of these six legs.
- **AC-CKPT-8** Given any manifest produced in tests or runs, when
  it is inspected, then it contains no credential, token, or secret
  value, and no leg with absent credentials is recorded `live`.
  Verification: secret-pattern scan over manifest fixtures/output
  in `unittest`.

## G. Quality gates (phase 20; per-phase evidence in 17–19)

- **AC-GATE-1** Given the final v5 tree, when
  `python3 -m unittest discover -s tests` runs, then it exits 0
  with zero failures and zero errors (pre-existing by-design skips
  and expected failures recorded at `ad143d7` may remain, each
  named in phase evidence). Verification: recorded command output.
- **AC-GATE-2** Given each per-phase PR (17, 18, 19, 20) to `main`,
  when its checks complete, then the `foundation` CI check is
  green on that PR. Verification: PR check records linked from
  phase evidence.
- **AC-GATE-3** Given each per-phase PR to `main`, when its Muse
  review completes, then the review score is 5/5 with no open
  blocking findings, or the PR does not merge. No score is claimed
  for a review that did not run. Verification: PR review record.
- **AC-GATE-4** Given any phase, when its PR merges, then it merged
  to `main` only after AC-GATE-1 (for that phase's tree), AC-GATE-2,
  and AC-GATE-3 all hold for that PR. Verification: merge-record
  cross-check in the phase 20 audit.
- **AC-GATE-5** Given the close of phase 20, when the milestone
  audit is read, then every criterion AC-* above maps to evidence
  (test output, probe result, CI/PR record, or an honest
  `simulated`/`unavailable`/inconclusive record for an unrun live
  leg) and zero criteria are unmapped. Verification: audit mapping
  file assertion.
- **AC-GATE-6** Given the final v5 tree, when submodule status is
  checked, then `gsd-core/` and `plugins/` contents are byte-identical
  to their `ad143d7` pins (no v5 phase edited or copied them).
  Verification: submodule status/diff assertion.

## Non-negotiable honesty rules (all phases)

- NEVER fake a pass: no substrate leg, gate, or review is recorded
  as passed/live/5/5 unless it actually ran and was observed in
  that phase's evidence.
- Live only when env credentials present: every `live` status in a
  manifest or phase record must be traceable to credentials present
  in that run's environment and an observed live result.
- IDs stable: AC-* IDs in this file are stable for the milestone; a
  criterion that changes is amended by superseding text under the
  same ID with the change noted in phase evidence, never renumbered.
