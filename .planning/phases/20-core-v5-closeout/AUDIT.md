# Phase 20 — Milestone v5 "Core" Audit (AC-GATE-5)

Closeout audit for milestone v5 "Core" (phases 16–20), commissioned on
`main` @ `ad143d7` in `.planning/phases/16-core-v5/{CONTEXT,PLAN,
REQUIREMENTS}.md`. This file maps **every** AC-* criterion
(REBRAND-1..4, LICENSE-1..3, CHANGELOG-1..2, INSTALL-1..3, APP-1..6,
CKPT-1..8, GATE-1..6 — 32 criteria) to evidence, or to an honest
`simulated` / `unavailable` / inconclusive record. Zero criteria are
unmapped.

Honesty rule (REQUIREMENTS.md, CONTEXT decision 3): no leg, gate, or
review is recorded as passed/live/5/5 unless it actually ran and was
observed. This audit ran **no** gates, tests, linters, or formatters
(per the closeout assignment); test/CI/review results below are the
recorded results from the per-phase PRs and the parent session, cited
as records — not re-executed here. File-level assertions marked
"read at audit time" were read on the final tree (`eee782f`, branch
`feat/core-v5-closeout`) while writing this audit.

Evidence vocabulary:

- **pass (recorded)** — a recorded run/PR record shows the Then clause
  held for that phase's tree.
- **pass (file read)** — the named assertion holds by direct read on
  the tree at `eee782f` (the tree into which phases 17–19 merged).
- **simulated / unavailable** — the criterion's own terms require this
  status when credentials are absent (AC-CKPT-5/6/7); that is a pass
  of the criterion as written, and explicitly *not* a live pass.
- **inconclusive / parent-to-verify** — no recorded run covers this
  exact claim yet; stated plainly, never upgraded to pass.

## 1. Per-phase PR table

| Phase | PR | Merge commit on `main` | Muse review (recorded) | `foundation` CI (recorded) | Local unittest (recorded, parent session) |
|---|---|---|---|---|---|
| 16–17 | #51 | `ce6e4d6` | 5/5 round 1, armed @ `d4e50eb` | pass | 746 tests OK (parent local) |
| 18 | #52 | `de58cc6` | 5/5 round 1, armed @ `9e9506e` | pass | 766 OK (parent local; +20 `core_app` tests) |
| 19 | #53 | `eee782f` (merged 2026-12-14T09:36:01Z) | 5/5 at final head `77c6bb3` (run 49254880952), armed auto-merge @ `77c6bb3` | pass, 34 s, at head `77c6bb3` | 796 OK at pre-loop base `b535b72` (parent-verified before the Muse fix loop) |
| 20 | (this closeout PR) | not yet merged at audit-writing time | **not yet run — inconclusive** | **not yet run — inconclusive** | **not re-run by this audit — inconclusive** |

Tracking: Linear parent SPE-48437, subs SPE-48438..442; Notion
`https://app.notion.com/p/436bc1a0c7ae81e9a4cfc7d424018bb9?pvs=204`.

### PR #53 Muse fix-loop history (recorded truthfully)

Phase 19's review did **not** pass on the first round. The recorded
loop on PR #53, in order:

| Head | Recorded Muse result |
|---|---|
| `b535b72` (pre-loop base) | parent local: 796 tests OK; Muse loop then started |
| `cd979c0` | fix-loop head (score not separately recorded in shared evidence) |
| `a7c83cc` | fix-loop head (score not separately recorded in shared evidence) |
| `cb58a73` | 4/5 — capped, incumbent-missing |
| `2a8fadf` | 2.5/5 |
| `8cc359d` | 1.5/5 — `foundation` red on a Muse auth test |
| `2d0e685` | 3/5 |
| `77c6bb3` | **5/5 — run 49254880952; `foundation` pass (34 s) at this head; armed auto-merge; merged as `eee782f`** |

The final merged tree (`eee782f`) therefore carries the Muse-loop
hardening: 401 unauthenticated capture/rollback responses, roots
confinement, project existence/overlap validation, and
symlink/mode/empty-dir snapshot fidelity. Only the final 5/5 is a
merged-tree claim; the oscillating intermediate scores above are part
of the record and are not smoothed over. No Muse score is claimed for
any head other than those listed, and none for the phase-20 PR.

## 2. Criterion → evidence mapping

### A. Rebrand (phase 17, PR #51 @ `ce6e4d6`)

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-REBRAND-1 | pass (file read) | `README.md` line 1 reads `# Core (gsd-pstack)`; the introduction presents "Core" as the display name (`**Core** is the user-facing display name for this project …`) and no heading presents a different product name as the project name. Read at audit time on `eee782f`. |
| AC-REBRAND-2 | pass (recorded + diff read) | `git diff --name-only ad143d7 eee782f` touches only user-facing/app/test/planning surfaces — no repo path renamed, no `/gsd-poteto` command file, no `omp-plugin` path except `omp-plugin/scripts/install.sh` (the phase-17 installer lane, a named rebrand/installer surface). `git diff ad143d7 eee782f -- omp-plugin/registry/tools.json` is empty: the 42-tool registry ID set is unchanged. No path inside `gsd-core/` or `plugins/` appears (see AC-GATE-6). |
| AC-REBRAND-3 | pass (file read) | `docs/assets/icon.svg` (1005 B) and `docs/assets/banner.svg` (1.6K) both exist and are non-empty at audit time; `README.md` references the banner (`![gsd-pstack banner](../../../docs/assets/banner.svg)`) on line 3. |
| AC-REBRAND-4 | pass (recorded) | `/gsd-poteto` still resolves by its unchanged name: `README.md` retains the `/gsd-poteto` usage section, and the full unittest suites recorded per phase (746 OK at PR #51, 766 OK at PR #52) include the unchanged command surfaces with no command-name change. |

### B. AGPL-3.0-only holder line (phase 17, PR #51 @ `ce6e4d6`)

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-LICENSE-1 | pass (file read) | `LICENSE` opens "GNU AFFERO GENERAL PUBLIC LICENSE / Version 3, 19 November 2007" — the AGPL-3.0 text. Phase-17 commit `ce6e4d6` records the change as a LICENSE appendix/holder clarification with the text otherwise verbatim, license identified AGPL-3.0-only. |
| AC-LICENSE-2 | pass (file read) | `README.md` states the exact line `Copyright (C) 2026 Spectrum Web Co (@swcstudiospace)` and "licensed under the GNU AGPL-3.0-only license" in its introduction. |
| AC-LICENSE-3 | pass (file read) | `pyproject.toml` `[project]`: `license = { text = "AGPL-3.0-only" }` and `authors = [{ name = "Spectrum Web Co" }]`. Read at audit time. (No dedicated TOML-parse unittest is cited; the recorded full-suite runs above are the suite-level evidence, and the file assertion here is direct.) |

### C. CHANGELOG (phase 17, PR #51 @ `ce6e4d6`)

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-CHANGELOG-1 | pass (file read) | `CHANGELOG.md` head: `## [Unreleased]` appears above `## [1.0.0] - 2026-12-10`, containing `### Added` and `### Changed` sections. Read at audit time. |
| AC-CHANGELOG-2 | pass (file read) | The Unreleased entries name, verbatim in substance: checkpointing (PR-triggered global capture, all-or-none rollback); substrate adapters (Solana devnet, Databend/BendSQL, TimescaleDB, GreptimeDB, DragonflyDB, Hindsight, LightRAG, Anda/KIP) with "real interfaces with local/simulated legs now, and live legs only when the environment credentials are present (never a fake pass)"; the pinned Tornado app; the "Core" display rebrand; AGPL-3.0-only with Spectrum Web Co (@swcstudiospace); and the installer installing pinned dependencies. Read at audit time. |

### D. Installer / pinned Tornado (phase 17, PR #51 @ `ce6e4d6`)

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-INSTALL-1 | pass (file read) | `pyproject.toml`: `tornado>=6.4.1,<6.6`. `requirements.txt`: `tornado==6.4.1` (exact `==` pin, with a keep-in-sync comment naming `pyproject.toml` canonical). 6.4.1 satisfies the declared range. Read at audit time. |
| AC-INSTALL-2 | pass (recorded CI) with a stated gap | `omp-plugin/scripts/install.sh` installs from `${REPO_ROOT}/requirements.txt` via pip (lines 40–43, with honest warning fallbacks). The recorded green `foundation` runs on PRs #51–#53 install that same pinned set and import/run the Tornado app suites — supporting recorded evidence. **Gap:** no dedicated clean-environment installer transcript (fresh venv → installer → `import tornado` version probe) exists in the shared evidence; this audit does not fabricate one. The criterion is evidenced by the installer script read + CI installs, not by a clean-env run record. |
| AC-INSTALL-3 | pass (file read + recorded) | `.github/workflows/ci.yml` line 28: `python3 -m pip install -r requirements.txt` — same pin source as the installer, no second hard-coded version. The `foundation` check that runs after that install is recorded green on PRs #51, #52, and #53 (see §1). |

### E. Tornado app (phase 18, PR #52 @ `de58cc6`; hardening in PR #53)

All references are to `tests/test_core_app.py` (20 new tests recorded
at PR #52) unless noted. Recorded result for the suite: PR #52 parent
local 766 tests OK; Muse 5/5 round 1 armed @ `9e9506e`; `foundation`
pass.

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-APP-1 | pass (recorded) | `test_health_200_status_ok` (`GET /health` → 200, healthy/ready body). Also `test_checkpoint_http.py::test_health_still_ok` re-probes health alongside the checkpoint routes (phase 19). |
| AC-APP-2 | pass (recorded) | `test_version_200_app_core_version_str` and `test_version_reflects_env_app_name_and_version`; `test_version_and_display_name_exports` pins the "Core" display name/version exports. |
| AC-APP-3 | pass (recorded) | `test_defaults_with_no_environment`, `test_environment_overrides_every_field`, `test_configured_port_is_bound_from_env` (binds the env-configured port; no hard-coded-only config), `test_version_reflects_env_app_name_and_version`. |
| AC-APP-4 | pass (recorded) | `test_sigterm_clean_exit_and_port_released_via_env_port`, `test_sigint_clean_exit_and_port_released_via_cli_flags`, `test_sigterm_with_inflight_request_still_exits_cleanly` — clean exit, in-flight request handled, port released. |
| AC-APP-5 | pass (recorded) | `test_unknown_subcommand_404_frozen_shape` (explicit non-2xx) and `test_unknown_subcommand_runs_no_handler` (no handler runs). |
| AC-APP-6 | pass (recorded) | `test_registered_subcommand_result_returned`, `test_preregistered_version_subcommand`, `test_preregistered_help_subcommand_lists_sorted`; the pre-existing CLI surface is unchanged (39-file `ad143d7..eee782f` diff shows no CLI path change; recorded full suites green at PRs #52/#53). |

### F. Checkpointing (phase 19, PR #53 @ `eee782f`)

Recorded result: parent local 796 tests OK at pre-loop base
`b535b72`; final head `77c6bb3` Muse 5/5 (run 49254880952) +
`foundation` pass 34 s; merged `eee782f`. Final-tree hardening (401s,
roots confinement, existence/overlap validation, symlink/mode/
empty-dir fidelity) is carried in `eee782f` per §1.

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-CKPT-1 | pass (recorded) | `tests/test_checkpoint.py::test_capture_populates_every_project_field` (fixture config, ≥2 projects, per-field assertions on `name/path/head_sha/dirty/session_ids[]/manifest_digest` from actual captured state); `tests/test_checkpoint_http.py::test_capture_route_manifest_fields_and_store_files` (one global checkpoint via the HTTP trigger surface). |
| AC-CKPT-2 | pass (recorded) | `tests/test_checkpoint.py::test_validate_ok_and_missing_field_raises`; `tests/test_checkpoint_faults.py::test_missing_each_top_level_field_raises`, `test_wrong_network_raises` (`anchors.solana.network` exactly `devnet`), `test_bad_substrate_status_raises`, `test_valid_manifest_passes`. |
| AC-CKPT-3 | pass (recorded) | `tests/test_checkpoint.py::test_rollback_all_or_none_on_forced_failure`; `tests/test_checkpoint_faults.py::test_fail_projects_second_leaves_both_untouched`, `test_deleted_blob_leaves_both_untouched` — zero partially-restored projects. |
| AC-CKPT-4 | pass (recorded) | `tests/test_checkpoint.py::test_rollback_restores_byte_equal_state`; `tests/test_checkpoint_http.py::test_rollback_route_restores_bytes` (result names the restored `checkpoint_id`). |
| AC-CKPT-5 | pass as written; live leg **simulated/unavailable** | No Solana credentials existed on the dev host or the CI runner (shared evidence), so the mandatory no-credentials path is the recorded one: `tests/test_solana_ledger.py::test_env_cleared_is_simulated_with_nulls`, `test_env_removed_entirely_is_simulated_with_nulls`, `test_bogus_keypair_path_never_live`, `test_bogus_core_solana_keypair_never_live`, `test_never_raises_on_garbage_env_values` — `network: devnet`, `status: simulated`, null signature/slot, never fabricated live. The live branch is unit-covered only as a guard (`test_live_only_with_observed_signature_and_slot_and_memo_truncated`, `test_unavailable_when_slot_not_observed_despite_signature`); **no live devnet transaction was run or observed in v5** — see §3. |
| AC-CKPT-6 | pass as written; live leg **simulated/unavailable** | `tests/test_checkpoint.py::test_databend_adapter_round_trip_and_ddl` (adapter round-trip through the real interface against the local/simulated leg + mounted DDL assertion; DDL at `schema/databend_checkpoint.sql`, present in the `ad143d7..eee782f` diff). **Gap/honesty:** no `CORE_DATABEND_LIVE=1` + DSN + `bendsql` live round-trip was observed in v5 — no Databend credentials existed on host or CI. The live gate exists in `core_app/adapters.py` (`CORE_DATABEND_LIVE=1`, `DATABEND_DSN`, `bendsql` observed success) but remains unproven — see §3. |
| AC-CKPT-7 | pass as written; legs **simulated** | `tests/test_checkpoint.py::test_default_adapters_simulated_without_credentials` — TimescaleDB, GreptimeDB, DragonflyDB, Hindsight, LightRAG, and Anda/KIP each exercised through their interface with no credentials return the simulated-leg result, record `substrate{<resource>}.status: simulated`, and carry a payload `digest`; never `live`. No criterion required a live pass from these six legs. |
| AC-CKPT-8 | pass (recorded) | `tests/test_checkpoint.py::test_manifest_contains_no_secret_and_no_fake_live`; `tests/test_checkpoint_faults.py::test_manifest_and_snapshots_contain_no_secret`; `tests/test_solana_ledger.py` garbage-env tests (no secret value, no fake-live status). Final-tree reinforcement in `eee782f`: unauthenticated capture/rollback return 401 (`tests/test_checkpoint_http.py::test_unauthorized_capture_and_rollback_401`). |

### G. Quality gates (phase 20; per-phase evidence in §1)

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-GATE-1 | pass (recorded, per-phase trees); **final-tree run inconclusive at audit-writing time** | Recorded full-suite results: 746 OK (PR #51 tree), 766 OK (PR #52 tree), 796 OK at PR #53 pre-loop base `b535b72`. **Gap:** this audit ran no unittest (skipped per assignment), and the final merged head `77c6bb3`/`eee782f` carries Muse-loop hardening commits after `b535b72`; no recorded full-suite run at exactly `eee782f` is in the shared evidence. Parent-to-verify: one `python3 -m unittest discover -s tests` on the closeout tree before claiming AC-GATE-1 for the final tree. Not fabricated here. |
| AC-GATE-2 | pass (recorded) for phases 17–19; **phase-20 PR inconclusive** | `foundation` recorded green on PR #51 (`ce6e4d6`), PR #52 (`de58cc6`), and PR #53 at final head `77c6bb3` (34 s). The phase-20 closeout PR carrying this audit has no recorded `foundation` result yet — inconclusive until its CI completes. |
| AC-GATE-3 | pass (recorded) for phases 17–19; **phase-20 PR inconclusive** | Muse 5/5 recorded: PR #51 round 1 armed @ `d4e50eb`; PR #52 round 1 armed @ `9e9506e`; PR #53 at final head `77c6bb3` (run 49254880952) after the oscillating loop in §1. No score is claimed for any review that did not run; the phase-20 PR has no Muse result yet. |
| AC-GATE-4 | pass (recorded) for phases 17–19 | Each of PRs #51/#52/#53 merged to `main` only at a head where the recorded unittest result, green `foundation`, and Muse 5/5 all held (§1 table): #51 → `ce6e4d6`, #52 → `de58cc6`, #53 → `eee782f` via armed auto-merge at the 5/5 head `77c6bb3`. Phase 20's own merge is subject to the same cross-check by the parent/releng lane and is not claimed here. |
| AC-GATE-5 | pass (this file) | This audit maps all 32 AC-* criteria above to evidence or an honest non-pass record; zero criteria unmapped. Count: REBRAND 4 + LICENSE 3 + CHANGELOG 2 + INSTALL 3 + APP 6 + CKPT 8 + GATE 6 = 32. |
| AC-GATE-6 | pass (verified at audit time, read-only) | Instruction: `git ls-tree <rev> gsd-core plugins` at `ad143d7` and at `eee782f`, compare the mode-160000 commit pins. Result (run read-only while writing this audit): at `ad143d7` — `gsd-core` = `bc63f5476676e6dcc47cb258aa0ed448715badcc`, `plugins` = `86f7cdeff476dad1196e2edc7137488e68b97788`; at `eee782f` — **identical pins**; also identical at current `HEAD` (`eee782f`). No v5 phase edited or copied submodule contents (consistent with the diff path list in AC-REBRAND-2). |

## 3. Live-leg honesty section

Shared evidence for the whole milestone: **no Solana, Databend,
TimescaleDB, GreptimeDB, DragonflyDB, Hindsight, LightRAG, or Anda
credentials existed on the dev host or the CI runner at any point in
v5.** Every substrate leg is therefore simulated/unavailable as
designed, and **no live leg is claimed anywhere** in this audit or in
the phases 17–19 records. Criteria AC-CKPT-5/6/7 pass *as written*
(their no-credentials branches mandate `simulated`/`unavailable`);
that is not a live pass for any leg.

| Leg | v5 status (honest) | Where the live gate sits in code | Credential/condition that would prove it live |
|---|---|---|---|
| Solana devnet anchor | `simulated` (null signature/slot); live branch unit-guarded only | `core_app/ledger.py`: requires `SOLANA_PRIVATE_KEY_PATH` (or `CORE_SOLANA_KEYPAIR`) + observed `solana` CLI memo + confirm signature/slot | A funded devnet keypair at `SOLANA_PRIVATE_KEY_PATH`, then an observed run recording real `signature` + `slot` with `status: live` |
| Databend/BendSQL | `simulated`; DDL mounted (`schema/databend_checkpoint.sql`), simulated round-trip tested | `core_app/adapters.py`: requires `CORE_DATABEND_LIVE=1` + `DATABEND_DSN` + `bendsql` on PATH, observed insert/select round-trip | `CORE_DATABEND_LIVE=1`, a valid `DATABEND_DSN`, and `bendsql` installed; then an observed live write/read-back |
| TimescaleDB | `simulated` (interface + simulated leg) | Stub/interface in `core_app/adapters.py`; status recorded per AC-CKPT-7 | TimescaleDB DSN/credentials in env + a run recording `status: live` with observed round-trip |
| GreptimeDB | `simulated` | Same adapter surface | GreptimeDB endpoint/credentials in env + observed live round-trip |
| DragonflyDB | `simulated` | Same adapter surface | DragonflyDB endpoint/credentials (RESP/Redis-compatible) + observed live round-trip |
| Hindsight | `simulated` | Same adapter surface | Hindsight endpoint/API credential in env + observed live round-trip |
| LightRAG | `simulated` | Same adapter surface | LightRAG endpoint/API credential in env + observed live round-trip |
| Anda/KIP | `simulated` | Same adapter surface | Anda/KIP endpoint/credential in env + observed live round-trip |

Until those credentials exist and a run observes them, each leg
remains **unproven-live** regardless of interface completeness. The
code paths are real; the live evidence is not yet earned.

## 4. Open items for the parent (not hidden)

1. **AC-GATE-1 final tree**: run `python3 -m unittest discover -s
   tests` once on the closeout tree (recorded runs cover the
   per-phase trees and PR #53's pre-loop base `b535b72`, not exactly
   `eee782f`).
2. **AC-INSTALL-2 clean-env transcript**: a fresh-environment
   installer run + `import tornado` version probe would close the
   stated gap; CI's pinned install on PRs #51–#53 is the current
   supporting evidence.
3. **Phase-20 PR gates**: AC-GATE-2/3/4 for this closeout PR itself
   are inconclusive until its `foundation` and Muse records exist.
4. **All live legs** (§3): unproven until credentials are present
   and a live run is observed.

## 5. Method note

Written by editing only this file. Read-only inputs: phase-16
CONTEXT/PLAN/REQUIREMENTS, `README.md`, `LICENSE`, `CHANGELOG.md`,
`pyproject.toml`, `requirements.txt`, `.github/workflows/ci.yml`,
`omp-plugin/scripts/install.sh` (grep), `docs/assets/` listing,
test-name inventories in `tests/test_core_app.py`,
`tests/test_checkpoint*.py`, `tests/test_solana_ledger.py`, and
`git ls-tree` / `git diff --name-only` (read-only) for AC-GATE-6 and
AC-REBRAND-2. PR numbers, merge SHAs, Muse scores, `foundation`
results, and local test counts are the recorded shared
evidence supplied with the closeout assignment; nothing here claims
a gate, score, or live leg that the records do not show.
