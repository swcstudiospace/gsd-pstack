# Phase 24 — Milestone v6 "Subcommands" Audit (AC-GATE-5)

Closeout audit for milestone v6 "Subcommands" (phases 21–24),
commissioned in `.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`
(16 ACs + the frozen 20-row contract table) over `main` @ `ad0d00b`
(branch `feat/core-v6-closeout` off `main`; `gsd-core/` + `plugins/`
read-only, pins unchanged since `ad143d7` — parent verifies at join).
This file maps **every** AC criterion — AC-SELECT-1, AC-SELECT-2,
AC-CODE-1, AC-CODE-2, AC-TEST-1, AC-REG-1, AC-REG-2, AC-REG-3,
AC-DOC-1, AC-DOC-2, AC-ROUTE-1, AC-GATE-1, AC-GATE-2, AC-GATE-3,
AC-GATE-4, AC-GATE-5 — and **every** one of the 20 contract rows
(1 planning-stats … 20 blast-radius-scan) to evidence, or to an
honest `simulated` / `unavailable` / inconclusive record.
Zero ACs and zero rows are unmapped.

Honesty rule (REQUIREMENTS.md §Non-negotiable honesty rules): no leg,
gate, or review is recorded as passed/live/5/5 unless it actually ran
and was observed. This audit ran **no** gates, tests, linters, or
formatters (per the closeout assignment: skip ALL gates/tests/
linters/formatters; edit/write only this file). Test/CI/review
results below are the recorded results from the per-phase PRs
(#56/#57/#58) and the parent session, cited as records — not
re-executed here. File-level assertions marked "read at audit time"
were read read-only on the final tree at `ad0d00b` while writing
this audit (existence/exec-bit listings, registry/doc greps,
`git ls-tree` / `git diff --name-only` over the submodule paths).

Evidence vocabulary:

- **pass (recorded)** — a recorded run/PR record shows the Then
  clause held for that phase's tree.
- **pass (read at audit time)** — the named assertion holds by
  direct read on the tree at `ad0d00b` (the tree into which
  phases 21–23 merged).
- **simulated / unavailable** — the criterion's own terms require
  this status for a host leg when present/absent (live
  `git status --porcelain` in merge-conflict-scan, live `git log`
  in work-digest): the fixture-file leg is the proven leg; the live
  leg is explicitly *not* claimed live-pass here.
- **inconclusive / parent-to-verify** — no recorded run covers this
  exact claim yet; stated plainly, never upgraded to pass.

Tracking (briefed in the closeout assignment, not re-read here):
Linear parent SPE-48751, subs SPE-48752..755; Notion v6 page;
ultrathink graph `ut-babdc3b0e7-fc90c42f` rows synced per PR.

## 1. Per-wave PR table

| Phase | PR | Merge commit on `main` | Muse review (recorded) | `foundation` CI (recorded) | Local unittest (recorded, parent session) |
|---|---|---|---|---|---|
| 21 (spec) | #56 | `a0e54be` | 5/5 round 1 @ `cae9dff` | pass | n/a (docs/spec PR; foundation pass recorded) |
| 22 (wave 1) | #57 | `d6397ba` | 5/5 armed @ `0ec3f66` after fix loops (see §1.1; not a first-round pass) | pass at final armed head `0ec3f66` (after earlier red, see §1.1) | wave-1 190 OK (parent local); full suite at the `b9ca6c1` tree: 1147 OK (1 skipped, 4 expected failures) |
| 23 (wave 2) | #58 | `ad0d00b` | 5/5 round 1 @ `381e6bc`, no fix loop | pass, 1m2s, at head `381e6bc` | wave-2 158 OK (parent local); full suite as above |
| 24 (this closeout) | (this closeout PR) | not yet merged at audit-writing time | **not yet run — inconclusive** | **not yet run — inconclusive** | **not re-run by this audit — inconclusive** |

Parent-local records cited above (not re-run by this audit):
wave-1 190 OK; wave-2 158 OK; full suite 1147 OK (1 skipped,
4 expected failures) at the `b9ca6c1` tree; `catalog_lint`
'62 tools in sync'; `quality_gate` links OK.

### 1.1 PR #57 fix-loop history (recorded truthfully — NOT a first-round pass)

Phase 22 / wave 1 did **not** pass review/CI on the first round.
The recorded loop on PR #57, in order, over wave-1 base `9bbe394`:

| Head | Recorded result |
|---|---|
| `9bbe394` (wave-1 base) | `foundation` red — recorded prerequisite failure before the Muse findings below |
| `65a3cc2` (parent ELOOP fix) | Parent ELOOP fix; merged via the `d3509f8` merge commit onto the PR branch |
| `aa920c0` | Muse 3/5, capped — open blocking findings **F-1** (nyquist substring: REQ-1 vs REQ-10 false match in `nyquist-gap-audit`) and **F-2** (`progress_report` blocker-depth) |
| `d8de795` | Fix-loop head addressing F-1/F-2 (intermediate recorded score not separately stated in the shared evidence; not claimed here) |
| `0ec3f66` | **Muse 5/5, armed**; `foundation` green at this head; merged as `d6397ba` |

Only the final 5/5@green claim attaches to the merged tree
(`d6397ba`); the red-`foundation` start, the ELOOP fix, and the
3/5-capped round are part of the record and are not smoothed over.
This matches the house honesty rule in REQUIREMENTS.md: no
score/green is claimed for a check that did not run at that head.

### 1.2 PRs #56 and #58 (recorded, single-round)

- PR #56 (phase 21 spec): Muse **5/5 round 1 @ `cae9dff`**,
  `foundation` pass; merged `a0e54be`. This is the PR that froze
  the 20 (AC-SELECT-1/2) and the 16 ACs audited here.
- PR #58 (phase 23 wave 2): Muse **5/5 round 1 @ `381e6bc`**,
  `foundation` pass in 1m2s, no fix loop; merged `ad0d00b`.
  Parent local: wave-2 158 OK (see §1).

## 2. AC mapping (all 16)

| Criterion | Verdict | Evidence |
|---|---|---|
| AC-SELECT-1 | pass (recorded + read at audit time) | Frozen twenty in REQUIREMENTS.md §The v6 twenty: exactly 20 names, wave 1 = rows 1–10 (planning-stats, progress-report, nyquist-gap-audit, workflow-forensics, thread-store, handoff-packet, plan-import-check, docs-ingest-inventory, codebase-inventory, milestone-close-check), wave 2 = rows 11–20 (pstack-docs-check, new-plugin-pr-check, marketplace-inventory, orchestrate-plan-check, merge-conflict-scan, pr-tidy-check, bench-claim-check, verification-map-check, work-digest, blast-radius-scan), in CONTEXT selection order, never renumbered. At `d1af2b5` the registry held 42 names (AUDIT-EVIDENCE.md re-derivation: `grep -c '"name":'` → 42); no v6 name collides with those 42 or each other — the set assertion is the registry parse at 62 after wave 2 (read at audit time: `grep -c '"name":' omp-plugin/registry/tools.json` → 62, and every one of the 20 names above greps present exactly as `"name": "<tool>"` in `tools.json`). PR #56 @ `a0e54be` froze the table (Muse 5/5 r1 @ `cae9dff`). 42 + 20 = 62 distinct. |
| AC-SELECT-2 | pass (read at audit time + AUDIT-EVIDENCE.md) | All 20 upstream paths exist and are read, never edited: AUDIT-EVIDENCE.md records the re-derivation at `d1af2b5` ("all 20 upstream paths in the frozen table exist"; the one miss, `gsd-core/skills/gsd-milestone-closeout-audit`, is why milestone-close-check maps to the existing `gsd-core/skills/gsd-complete-milestone`). Re-checked read-only at audit time on `ad0d00b`: `gsd-core/skills/gsd-stats`, `gsd-progress`, `gsd-validate-phase`, `gsd-forensics`, `gsd-thread`, `gsd-pause-work`, `gsd-import`, `gsd-ingest-docs`, `gsd-map-codebase`, `gsd-complete-milestone` and `plugins/scripts/check-pstack-docs.mjs`, `plugins/scripts/check-new-plugin-pr.mjs`, `plugins/scripts/validate-plugins.mjs`, `plugins/orchestrate/skills/orchestrate`, `plugins/cursor-team-kit/skills/fix-merge-conflicts`, `plugins/cursor-team-kit/skills/make-pr-easy-to-review`, `plugins/pstack/skills/benchmark-checklist`, `plugins/pstack/skills/create-verification-skill`, `plugins/cursor-team-kit/skills/what-did-i-get-done`, `plugins/pstack/skills/blast-radius` — 20/20 present. Per-row upstream paths are in §3. |
| AC-CODE-1 | pass (read at audit time; `--help`/stdlib legs recorded per-wave) | All 20 scripts exist executable at `omp-plugin/scripts/<underscores>.py` — read at audit time (`ls -l` exec-bit present, `-rwxr-xr-x`, for all 20: planning_stats.py, progress_report.py, nyquist_gap_audit.py, workflow_forensics.py, thread_store.py, handoff_packet.py, plan_import_check.py, docs_ingest_inventory.py, codebase_inventory.py, milestone_close_check.py, pstack_docs_check.py, new_plugin_pr_check.py, marketplace_inventory.py, orchestrate_plan_check.py, merge_conflict_scan.py, pr_tidy_check.py, bench_claim_check.py, verification_map_check.py, work_digest.py, blast_radius_scan.py). The `--help` exits-0 + stdlib-only-import legs are pinned by the per-tool tests (AC-TEST-1) and recorded green in the wave suites (wave-1 190 OK, wave-2 158 OK, PRs #57/#58; §1) — not re-run by this audit. |
| AC-CODE-2 | pass (recorded) | Exit canon 0 clean / 1 findings / 2 usage-malformed, sorted deterministic JSON on stdout for 0/1 (errors on stderr for 2), `--self-test` over tempfile fixtures exiting 0 — pinned per tool by `tests/test_<underscores>.py` (AC-TEST-1) and by each script's `--self-test` leg in its registry `done_check` (§3, column "done_check leg"). Recorded green at PR #57 (wave-1 190 OK parent local; Muse 5/5 armed @ `0ec3f66`) and PR #58 (wave-2 158 OK; Muse 5/5 r1 @ `381e6bc`). Not re-run by this audit. F-1/F-2 hardening from the PR #57 loop (nyquist substring, progress_report blocker-depth) merged in `d6397ba` is part of this leg (see §1.1). |
| AC-TEST-1 | pass (read at audit time + recorded) | All 20 test files exist — read at audit time: `tests/test_planning_stats.py`, `test_progress_report.py`, `test_nyquist_gap_audit.py`, `test_workflow_forensics.py`, `test_thread_store.py`, `test_handoff_packet.py`, `test_plan_import_check.py`, `test_docs_ingest_inventory.py`, `test_codebase_inventory.py`, `test_milestone_close_check.py`, `test_pstack_docs_check.py`, `test_new_plugin_pr_check.py`, `test_marketplace_inventory.py`, `test_orchestrate_plan_check.py`, `test_merge_conflict_scan.py`, `test_pr_tidy_check.py`, `test_bench_claim_check.py`, `test_verification_map_check.py`, `test_work_digest.py`, `test_blast_radius_scan.py` — discovered by `python3 -m unittest discover -s tests`, tempfile fixtures, happy/findings/malformed (0/1/2) + `--self-test` legs pinned per REQUIREMENTS.md §C. Per-file and full-suite green recorded at PRs #57/#58 (wave-1 190 OK, wave-2 158 OK parent local; full suite 1147 OK, 1 skipped, 4 expected failures at `b9ca6c1`) — not re-run by this audit. |
| AC-REG-1 | pass (read at audit time) | Every v6 record in `omp-plugin/registry/tools.json` is present (read at audit time: all 20 names grep as `"name": "<tool>"`; e.g. pstack-docs-check @ `tools.json:1571`, new-plugin-pr-check @ `:1608`, marketplace-inventory @ `:1645`, orchestrate-plan-check @ `:1683`, merge-conflict-scan @ `:1720`) and follows the estate-code shape in REQUIREMENTS.md §D (`suite_entry: null`, `entry_point {type: code, ref: omp-plugin/scripts/<underscores>.py}`, `coverage: covered`, `verification.ww_task: null`, `playbooks: []`, `artefacts: [script, test]`, `state_dir: .gsd/<name>`, `done_check` = table text) — validated clean by `tool_registry.py validate` / `catalog_lint.py` per-wave (AC-REG-3; parent record: `catalog_lint` '62 tools in sync'). Resolvable refs = the AC-CODE-1/AC-TEST-1 files whose existence is read at audit time above. |
| AC-REG-2 | pass (read at audit time + recorded) | Registry holds **62** after wave 2 (read at audit time: `grep -c '"name":' omp-plugin/registry/tools.json` → 62; 52 after wave 1 recorded at PR #57 `d6397ba`). The five pin sites, read at audit time, all read 62: `tests/test_tool_registry.py:68` (`assertEqual(len(data["tools"]), 62)`) and `:73` (`len(by_name), 62`); `tests/test_catalogue_conformance.py:98` (`len(ENTRIES), 62`) and `:105` (`len(loaded["tools"]), 62`); `tests/test_ralph_milestone_tool.py:500` (`len(names), 62`). No `42` pin remains after wave 1 and no `52` pin remains after wave 2 at these sites. |
| AC-REG-3 | pass (recorded) | `tool_registry.py validate` and `catalog_lint.py` exit 0 clean over the new records (unique names, unique non-null `suite_entry`, resolvable refs/artefacts) — recorded per wave at PRs #57/#58 (parent local: `catalog_lint` '62 tools in sync'; `quality_gate` links OK). Also AC-GATE-2. Not re-run by this audit. |
| AC-DOC-1 | pass (read at audit time) | `omp-plugin/docs/command-suite.md` `## Core tools` table (:1075) carries one row per v6 tool — read at audit time: every one of the 20 script paths greps present in the table (`omp-plugin/scripts/planning_stats.py` @ `:1100` … `omp-plugin/scripts/blast_radius_scan.py` @ `:1119`), each row naming the script, its role from the contract table, and its `python3 omp-plugin/scripts/<underscores>.py --help` invocation. 10 rows after wave 1 (PR #57), 20 after wave 2 (PR #58). |
| AC-DOC-2 | pass (read at audit time) | `omp-plugin/skills/gsd-poteto/SKILL.md:120` reads "one of the **62** tools registered in `omp-plugin/registry/tools.json` (validated by `omp-plugin/scripts/tool_registry.py`, guarded by `catalog_lint.py`)" — equals the live registry count read at audit time (62, AC-REG-2). (52 after wave 1 per PR #57; 42 before wave 1.) |
| AC-ROUTE-1 | pass (recorded) | Frozen selection corpus (`tests/test_selection_corpus.py`) and the ci-ship case in `tests/test_runner.py` green with corpus expectations unedited — recorded in the wave suites at PRs #57/#58 (wave-1 190 OK, wave-2 158 OK parent local; full suite 1147 OK at `b9ca6c1`). This is the leg that proves no new v6 `cues` entry out-ranks/ambiguates a frozen prompt into a park/flip. Not re-run by this audit. |
| AC-GATE-1 | pass (recorded) | `python3 -m unittest discover -s tests` exits 0 with zero failures/errors after each wave — recorded: wave-1 190 OK (PR #57), wave-2 158 OK (PR #58), full suite 1147 OK (1 skipped, 4 expected failures) at the `b9ca6c1` tree (parent local, §1). The 1 skipped + 4 expected failures are the pre-existing by-design records named in phase evidence, as the criterion permits. `foundation` CI green at the merged heads (§1) is the CI-side twin. Not re-run by this audit. |
| AC-GATE-2 | pass (recorded) | `catalog_lint.py` and `tool_registry.py validate` over `omp-plugin/registry/tools.json` exit 0 clean after each wave — recorded per-wave (parent local: `catalog_lint` '62 tools in sync'). Also AC-REG-3. Not re-run by this audit. |
| AC-GATE-3 | pass (recorded) for phases 21–23; **inconclusive** for this phase-24 PR until its own checks run | Per-phase PRs to `main`: #56 Muse 5/5 r1 @ `cae9dff` + `foundation` pass, merged `a0e54be`; #57 Muse **5/5 armed @ `0ec3f66`** + `foundation` green at that head, merged `d6397ba` — after the recorded non-clean loop in §1.1 (`foundation` red at base `9bbe394` → parent ELOOP fix `65a3cc2` via merge `d3509f8` → Muse 3/5-capped @ `aa920c0` for F-1/F-2 → `d8de795` → 5/5 armed @ `0ec3f66`); #58 Muse 5/5 r1 @ `381e6bc` + `foundation` pass 1m2s, merged `ad0d00b`. No score/green is claimed for a check that did not run: the phase-24 closeout PR's own Muse/`foundation` are **not yet run at audit-writing time — inconclusive, parent-to-verify at join/PR**; it does not merge on this audit's say-so. |
| AC-GATE-4 | pass (read at audit time, read-only git) | Submodule pins read read-only at audit time via `git ls-tree`: at `HEAD` (`ad0d00b1c07f05737f942aff5e756437384b69a3`) — `gsd-core` = `bc63f5476676e6dcc47cb258aa0ed448715badcc`, `plugins` = `86f7cdeff476dad1196e2edc7137488e68b97788` (mode 160000 commit). Identical at `d1af2b5` (the commissioning pin) and at `ad143d7` (v5 pin, per `git ls-tree ad143d7`): same two shas. `git diff --name-only d1af2b5..ad0d00b -- gsd-core plugins` → empty (no v6 path under either submodule). Parent additionally verifies the pins at join (assignment instruction). |
| AC-GATE-5 | pass (this file) | This audit maps all 16 ACs (§2) and all 20 contract rows (§3) to evidence or an honest simulated/unavailable/inconclusive record; zero criteria/rows unmapped. Verification is this mapping file's assertion, read against REQUIREMENTS.md. The phase-24 PR's own checks remain inconclusive per AC-GATE-3 until they run. |

## 3. Contract-row mapping (all 20 — INPUT -> OUTPUT -> EXIT, done_check)

Shape for every row (REQUIREMENTS.md §The v6 twenty): `INPUT ->
OUTPUT -> 0 clean / 1 findings / 2 usage-malformed`, sorted
deterministic JSON; `done_check` is the exact registry text
(AC-REG-1). "File read" below = script exec-bit + test file +
registry name + docs row + upstream path all read read-only at
audit time on `ad0d00b` (see §2 AC-CODE-1 / AC-TEST-1 / AC-REG-1 /
AC-DOC-1 / AC-SELECT-2 for the batch listings). Exit-leg results
(0/1/2 + `--self-test`) are the recorded wave-suite greens
(wave-1 190 OK, wave-2 158 OK; full 1147 OK at `b9ca6c1`) — this
audit re-ran none of them.

| # | name (wave) | upstream path | script / test | Evidence pointer |
|---|---|---|---|---|
| 1 | planning-stats (1, gsd) | `gsd-core/skills/gsd-stats` | `omp-plugin/scripts/planning_stats.py` / `tests/test_planning_stats.py` | File read (exec + test + registry `"name": "planning-stats"` + docs row `command-suite.md:1100`). done_check: `planning_stats.py --self-test exits 0 on a clean tempfile planning tree; tests/test_planning_stats.py passes (0/1/2 exits pinned)`. Recorded green PR #57 `d6397ba` (wave-1 190 OK). |
| 2 | progress-report (1, gsd) | `gsd-core/skills/gsd-progress` | `omp-plugin/scripts/progress_report.py` / `tests/test_progress_report.py` | File read. done_check: `progress_report.py --self-test exits 0 on a clean tempfile tree and names the next phase; tests/test_progress_report.py passes`. F-2 (blocker-depth) fixed in the PR #57 loop (`aa920c0` 3/5-capped → `d8de795` → `0ec3f66` 5/5 armed, §1.1). Recorded green at merged `d6397ba`. |
| 3 | nyquist-gap-audit (1, gsd) | `gsd-core/skills/gsd-validate-phase` | `omp-plugin/scripts/nyquist_gap_audit.py` / `tests/test_nyquist_gap_audit.py` | File read. done_check: `nyquist_gap_audit.py --self-test exits 0 on a fully-evidenced fixture phase and 1 on a gap fixture; tests/test_nyquist_gap_audit.py passes`. F-1 (REQ-1-vs-REQ-10 substring false-match) fixed in the PR #57 loop (§1.1). Recorded green at `d6397ba`. |
| 4 | workflow-forensics (1, gsd) | `gsd-core/skills/gsd-forensics` | `omp-plugin/scripts/workflow_forensics.py` / `tests/test_workflow_forensics.py` | File read. done_check: `workflow_forensics.py --self-test exits 0 on a clean fixture and names the seeded anomaly; tests/test_workflow_forensics.py passes`. Recorded green PR #57. |
| 5 | thread-store (1, gsd) | `gsd-core/skills/gsd-thread` | `omp-plugin/scripts/thread_store.py` / `tests/test_thread_store.py` | File read. Read/validate leg only by contract; upstream create/close interactivity stays host-side (**honest unavailable for the interactive leg** — no live claim). done_check: `thread_store.py --self-test exits 0 on a clean tempfile threads tree; tests/test_thread_store.py passes`. Recorded green PR #57. |
| 6 | handoff-packet (1, gsd) | `gsd-core/skills/gsd-pause-work` | `omp-plugin/scripts/handoff_packet.py` / `tests/test_handoff_packet.py` | File read. done_check: `handoff_packet.py --self-test exits 0 on a complete fixture tree; tests/test_handoff_packet.py passes`. Recorded green PR #57. |
| 7 | plan-import-check (1, gsd) | `gsd-core/skills/gsd-import` | `omp-plugin/scripts/plan_import_check.py` / `tests/test_plan_import_check.py` | File read. done_check: `plan_import_check.py --self-test exits 0 on a conforming fixture plan and 1 on a seeded conflict; tests/test_plan_import_check.py passes`. Read-only tool (writes nothing) per contract. Recorded green PR #57. |
| 8 | docs-ingest-inventory (1, gsd) | `gsd-core/skills/gsd-ingest-docs` | `omp-plugin/scripts/docs_ingest_inventory.py` / `tests/test_docs_ingest_inventory.py` | File read. done_check: `docs_ingest_inventory.py --self-test exits 0 on a clean tempfile docs tree; tests/test_docs_ingest_inventory.py passes`. Recorded green PR #57. |
| 9 | codebase-inventory (1, gsd) | `gsd-core/skills/gsd-map-codebase` | `omp-plugin/scripts/codebase_inventory.py` / `tests/test_codebase_inventory.py` | File read. done_check: `codebase_inventory.py --self-test exits 0 on a clean tempfile tree with exact counts; tests/test_codebase_inventory.py passes`. `.git/` excluded, submodule dirs listed not descended, per contract. Recorded green PR #57. |
| 10 | milestone-close-check (1, gsd) | `gsd-core/skills/gsd-complete-milestone` | `omp-plugin/scripts/milestone_close_check.py` / `tests/test_milestone_close_check.py` | File read. Upstream is the existing `gsd-complete-milestone` (the `gsd-milestone-closeout-audit` path does not exist — AUDIT-EVIDENCE.md, AC-SELECT-2). done_check: `milestone_close_check.py --self-test exits 0 on a complete fixture milestone and 1 on an incomplete one; tests/test_milestone_close_check.py passes`. Recorded green PR #57. |
| 11 | pstack-docs-check (2, task) | `plugins/scripts/check-pstack-docs.mjs` | `omp-plugin/scripts/pstack_docs_check.py` / `tests/test_pstack_docs_check.py` | File read (registry @ `tools.json:1571`). done_check: `pstack_docs_check.py --self-test exits 0 on a clean fixture tree and names the seeded dangling ref; tests/test_pstack_docs_check.py passes`. Recorded green PR #58 `ad0d00b` (wave-2 158 OK; Muse 5/5 r1 @ `381e6bc`). |
| 12 | new-plugin-pr-check (2, task) | `plugins/scripts/check-new-plugin-pr.mjs` | `omp-plugin/scripts/new_plugin_pr_check.py` / `tests/test_new_plugin_pr_check.py` | File read (registry @ `tools.json:1608`). done_check: `new_plugin_pr_check.py --self-test exits 0 on a qualifying fixture and 1 with reasons on a blocked one; tests/test_new_plugin_pr_check.py passes`. Recorded green PR #58. |
| 13 | marketplace-inventory (2, task) | `plugins/scripts/validate-plugins.mjs` (+ `plugins/README.md`) | `omp-plugin/scripts/marketplace_inventory.py` / `tests/test_marketplace_inventory.py` | File read (registry @ `tools.json:1645`). done_check: `marketplace_inventory.py --self-test exits 0 on a valid fixture marketplace and names the seeded missing field; tests/test_marketplace_inventory.py passes`. Stdlib schema-shape validator (no `ajv`) per contract. Recorded green PR #58. |
| 14 | orchestrate-plan-check (2, task) | `plugins/orchestrate/skills/orchestrate` | `omp-plugin/scripts/orchestrate_plan_check.py` / `tests/test_orchestrate_plan_check.py` | File read (registry @ `tools.json:1683`). done_check: `orchestrate_plan_check.py --self-test exits 0 on a complete fixture adapter set; tests/test_orchestrate_plan_check.py passes`. Recorded green PR #58. |
| 15 | merge-conflict-scan (2, task) | `plugins/cursor-team-kit/skills/fix-merge-conflicts` | `omp-plugin/scripts/merge_conflict_scan.py` / `tests/test_merge_conflict_scan.py` | File read (registry @ `tools.json:1720`). **Live `git status --porcelain` leg: honest `simulated`/`unavailable`** when the host leg is absent — the fixture mode (`--porcelain-file` + working-tree `<<<<<<<` scan) is the proven leg; no live pass claimed here. done_check: `merge_conflict_scan.py --self-test exits 0 on a clean fixture (porcelain file + tree) and 1 on seeded markers; tests/test_merge_conflict_scan.py passes`. Recorded green (fixture legs) at PR #58. |
| 16 | pr-tidy-check (2, task) | `plugins/cursor-team-kit/skills/make-pr-easy-to-review` | `omp-plugin/scripts/pr_tidy_check.py` / `tests/test_pr_tidy_check.py` | File read. done_check (table): `pr_tidy_check.py --self-test exits 0 on a tidy PR fixture and 1 with blocker findings on an untidy one; tests/test_pr_tidy_check.py passes` (blockers: diff/file-count ceiling, generated-only diff, missing test-file change alongside source change). Recorded green PR #58. |
| 17 | bench-claim-check (2, task) | `plugins/pstack/skills/benchmark-checklist` | `omp-plugin/scripts/bench_claim_check.py` / `tests/test_bench_claim_check.py` | File read. done_check: `bench_claim_check.py --self-test exits 0 on fully-evidenced claims and 1 on an unproven claim; tests/test_bench_claim_check.py passes`. Recorded green PR #58. |
| 18 | verification-map-check (2, task) | `plugins/pstack/skills/create-verification-skill` | `omp-plugin/scripts/verification_map_check.py` / `tests/test_verification_map_check.py` | File read. done_check: `verification_map_check.py --self-test exits 0 on a complete fixture map and 1 on a seeded gap; tests/test_verification_map_check.py passes`. Recorded green PR #58. |
| 19 | work-digest (2, task) | `plugins/cursor-team-kit/skills/what-did-i-get-done` | `omp-plugin/scripts/work_digest.py` / `tests/test_work_digest.py` | File read. **Live `git log` leg: honest `simulated`/`unavailable`** — stays host-side behind the `--events-file` fixture shape (commit-shaped `{sha,date,subject,files}`); the fixture-file mode is the proven leg in CI, no live pass claimed here. done_check: `work_digest.py --self-test exits 0 on a fixture event range with exact digest contents; tests/test_work_digest.py passes`. Recorded green (fixture legs) at PR #58. |
| 20 | blast-radius-scan (2, task) | `plugins/pstack/skills/blast-radius` | `omp-plugin/scripts/blast_radius_scan.py` / `tests/test_blast_radius_scan.py` | File read (docs row `command-suite.md:1119`). done_check: `blast_radius_scan.py --self-test exits 0 on a fixture tree with the exact affected set; tests/test_blast_radius_scan.py passes`. Recorded green PR #58. |

No row above is left without a script path, a test path, an
upstream path, a registry record, a docs row, and a recorded
wave result (or, for rows 5/15/19, the explicitly-scoped
host-only leg recorded as unavailable/simulated).

## 4. Honest-unavailable / simulated ledger (no live claim beyond this)

| Tool / leg | Status | Basis |
|---|---|---|
| merge-conflict-scan — live `git status --porcelain` unmerged paths | `simulated`/`unavailable` host-side when absent | Fixture `--porcelain-file` leg proven (row 15; PR #58 wave-2 158 OK). REQUIREMENTS.md honesty rules name this leg explicitly. |
| work-digest — live `git log` range | `simulated`/`unavailable` host-side | `--events-file` fixture leg proven (row 19; PR #58). Same honesty rule. |
| thread-store — upstream create/close interactivity | host-side, out of the covered estate leg | Contract scopes the tool to read/validate (row 5). |
| Phase-24 closeout PR — Muse score + `foundation` | **inconclusive at audit-writing time** | This PR had not run those checks when this file was written; parent-to-verify at join/PR (AC-GATE-3). Not claimed passed. |
| This audit's own test/gate execution | **not run** | Assignment: skip ALL gates/tests/linters/formatters. All green claims above are cited PR/parent records or read-at-audit-time file assertions. |

## 5. Closeout statement

Milestone v6 landed as four per-phase PRs — #56 spec (`a0e54be`,
Muse 5/5 r1 @ `cae9dff`), #57 wave 1 (`d6397ba`, Muse 5/5 armed
@ `0ec3f66` after the §1.1 loop incl. F-1/F-2 and the `65a3cc2`
ELOOP fix via `d3509f8`), #58 wave 2 (`ad0d00b`, Muse 5/5 r1
@ `381e6bc`, `foundation` 1m2s) — delivering the frozen twenty
(10 GSD-derived + 10 plugin-derived) as executable stdlib scripts
with tempfile unit tests, estate CODE registry records at 62
tools, docs rows, and routing safety intact. The two live-git
legs (merge-conflict-scan porcelain, work-digest `git log`) remain
honest host-side `simulated`/`unavailable` with fixture legs
proven, exactly as REQUIREMENTS.md prescribes. The only
outstanding verification is this phase-24 PR's own Muse/
`foundation` run (inconclusive until it executes) and the
parent's join-time pin re-verification.
