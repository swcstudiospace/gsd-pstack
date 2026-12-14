# Phase 21: Milestone v6 "Subcommands" — REQUIREMENTS

Machine-checkable acceptance criteria for milestone v6 "Subcommands"
(phases 21–24), commissioned in `CONTEXT.md` (same directory) on
`main` @ `d1af2b5` (v1–v5 COMPLETE, phases 1–20, PRs #1–#55; not
re-executed), with the selection evidence distilled in
`AUDIT-EVIDENCE.md` (same directory). Locked HITL decisions
(`CONTEXT.md`): `depth=all_code` (every new tool = executable Python
script + unittests), `selection=evidence_audit`,
`livelegs=allow_host` (honest simulated/unavailable when a host leg
is absent, never a faked pass), `landing=per_phase_prs` (21 spec,
22 wave-1, 23 wave-2, 24 closeout; Muse 5/5 + green foundation
per PR). `gsd-core/` and `plugins/` are read-only submodules.

Conventions (house format, as `.planning/phases/16-core-v5/REQUIREMENTS.md`):

- Every criterion is Given/When/Then and names its verification:
  `unittest` (`python3 -m unittest discover -s tests`), a
  script/`--self-test` exit-code probe, a file/grep assertion over
  named paths, a registry parse assertion, or a CI/PR record. A
  criterion passes only on the observed result named in its Then
  clause. An unrun leg is reported `simulated`/`unavailable`, never
  passed.
- Exit canon for every new script (cannon, `CONTEXT.md`; pattern
  `omp-plugin/scripts/cli_agent_lint.py`, `cursor_sdk_scan.py`,
  `roadmap_crud.py`, `planning_health.py`): `0` clean, `1` findings,
  `2` usage/malformed input. Output is sorted deterministic JSON
  (keys alphabetical); stdlib-only; `--self-test` over tempfile
  fixtures (no network, no host-only state required to pass).
- "Tool" below means one row of the frozen twenty (§The v6 twenty).
  `<underscores>` is the tool name with `-` replaced by `_`.
- Wave tags show where each criterion is proven: 22 = wave 1
  (GSD-derived 10), 23 = wave 2 (plugin-derived 10), 24 = closeout.

## A. Frozen selection (phase 21; CONTEXT decision 2)

- **AC-SELECT-1** Given `omp-plugin/registry/tools.json` at `d1af2b5`
  (42 tool names), when the v6 twenty in §The v6 twenty are read,
  then they are exactly 20 names — wave 1 = rows 1–10, wave 2 =
  rows 11–20, in `CONTEXT.md` selection order, never renumbered —
  and no name collides with any of the existing 42 or with another
  of the twenty. Verification: set assertion over the parsed
  registry names ∪ the table names (42 + 20 = 62 distinct after
  wave 2, 52 after wave 1).
- **AC-SELECT-2** Given the table, when each upstream path is
  checked, then every upstream path exists at `d1af2b5`
  (`gsd-core/skills/gsd-*` or `plugins/...` as listed) and is read,
  never edited, by the tool built for it. Verification:
  path-existence assertion for all 20 (as re-derived in
  `AUDIT-EVIDENCE.md`).

## B. Executable script per tool (phases 22–23; CONTEXT decision 1)

- **AC-CODE-1** Given any of the twenty, when its script path
  `omp-plugin/scripts/<underscores>.py` is checked, then the file
  exists, is executable, imports only the Python standard library,
  accepts `--help`, and runs from the repo root without network or
  new dependencies. Verification: file + exec-bit assertion;
  `python3 omp-plugin/scripts/<underscores>.py --help` exits 0;
  import scan restricted to stdlib module names.
- **AC-CODE-2** Given each script, when it is run (a) on its clean
  tempfile fixture, (b) on a seeded-findings fixture, and (c) on
  malformed/usage input, then it exits exactly `0`/`1`/`2`
  respectively, emits sorted deterministic JSON on stdout for
  `0`/`1` (errors on stderr for `2`), and `--self-test` (tempfile
  fixtures) exits 0. Verification: `--self-test` probe per script;
  exit codes pinned by AC-TEST-1 tests.

## C. Unit tests per tool (phases 22–23)

- **AC-TEST-1** Given any of the twenty, when `tests/` is listed,
  then `tests/test_<underscores>.py` exists, is discovered by
  `python3 -m unittest discover -s tests`, builds every fixture in
  a tempfile directory, and pins the happy (exit 0), findings
  (exit 1), and malformed (exit 2) legs of its table shape plus
  its `--self-test`. Verification: file/discovery assertion;
  per-file test run exits 0.

## D. Registry records (phases 22–23; CONTEXT decision 4)

Registry contract (verified in `CONTEXT.md` against `tools.json`):
fields `name`/`kind` (`gsd|swarm|task`)/`suite_entry` (string|null,
unique)/`workflow`/`subagent`/`termination`/`failure`/`skills[]`/
`cues` (`[[regex, weight]]`)/`verification{playbooks[], artefacts[],
done_check, ww_task}`/`coverage`
(`covered|ww-task|host-conditional|refuse-when-absent`)/
`entry_point{type: code|contract, ref}`/`state_dir` = `.gsd/<name>`;
`covered` ⇒ `ww_task` null and ≥1 verification leg; JSON keys
alphabetical, indent 2.

- **AC-REG-1** Given any of the twenty, when its record in
  `omp-plugin/registry/tools.json` is parsed, then it is an estate
  CODE record mirroring the existing estate-code cohort
  (`planning-health`, `cursor-sdk-scan`, `harness-drift`, …):
  `suite_entry: null`, `entry_point: {type: code, ref:
  omp-plugin/scripts/<underscores>.py}` (ref resolves to the
  AC-CODE-1 file), `coverage: covered`, `verification.ww_task:
  null`, `verification.playbooks: []`,
  `verification.artefacts: [omp-plugin/scripts/<underscores>.py,
  tests/test_<underscores>.py]`, `state_dir: .gsd/<name>`, and
  `done_check` equal to the table's text for that tool.
  Verification: registry parse assertions per record.
- **AC-REG-2** Given the registry, when it is counted after each
  wave PR merges, then it holds exactly 52 tools after wave 1
  (phase 22) and exactly 62 after wave 2 (phase 23), with the five
  pin sites updated to the same count in the same PR:
  `tests/test_tool_registry.py:68` and `:73`,
  `tests/test_catalogue_conformance.py:98` and `:105`,
  `tests/test_ralph_milestone_tool.py:500`. Verification:
  `len(tools)` parse assertion + grep of the five sites (no `42`
  pin remains after wave 1, no `52` pin remains after wave 2).
- **AC-REG-3** Given the registry after each wave, when
  `tool_registry.py validate` and `catalog_lint.py` run, then both
  exit 0 with no findings for the new records (unique names,
  unique non-null `suite_entry` values, resolvable refs/artefacts).
  Verification: recorded CLI output (also AC-GATE-2).

## E. Docs (phases 22–23)

- **AC-DOC-1** Given `omp-plugin/docs/command-suite.md`, when its
  `## Core tools` table is read, then it carries one row per v6
  tool landed to date (10 after wave 1, 20 after wave 2), each row
  naming `omp-plugin/scripts/<underscores>.py`, its role from the
  table, and its `--help` invocation. Verification: row-count +
  per-script grep assertions over the table.
- **AC-DOC-2** Given `omp-plugin/skills/gsd-poteto/SKILL.md:120`,
  when its dispatch prose is read, then the tool count it states
  equals the live registry count (52 after wave 1, 62 after wave
  2); before wave 1 lands it reads 42. Verification: exact-string/
  count grep against the parsed registry count.

## F. Routing safety (phases 22–23)

- **AC-ROUTE-1** Given any new record's `cues`, when the frozen
  selection corpus runs (`tests/test_selection_corpus.py`) and the
  ci-ship case in `tests/test_runner.py`, then every frozen
  prompt still selects its frozen winner (no new cue out-ranks or
  ambiguates it into a park/flip). Verification: both suites green
  with corpus expectations unedited.

## G. Quality gates (phases 22–24; per-wave evidence)

- **AC-GATE-1** Given the tree after each wave, when
  `python3 -m unittest discover -s tests` runs, then it exits 0
  with zero failures/errors (pre-existing by-design skips/expected
  failures recorded at `d1af2b5` may remain, each named in phase
  evidence). Verification: recorded command output.
- **AC-GATE-2** Given the tree after each wave, when
  `catalog_lint.py` and `tool_registry.py validate` run over
  `omp-plugin/registry/tools.json`, then both exit 0 clean.
  Verification: recorded CLI output.
- **AC-GATE-3** Given each per-phase PR (22, 23, 24) to `main`,
  when its checks complete, then the `foundation` CI check is
  green and the Muse review score is 5/5 with no open blocking
  findings, or the PR does not merge; no score/green is claimed
  for a check that did not run. Verification: PR check/review
  records in phase evidence.
- **AC-GATE-4** Given the final v6 tree, when submodule status is
  checked, then `gsd-core/` and `plugins/` contents are
  byte-identical to their `d1af2b5` pins, and the v6 diff touches
  no path under either submodule. Verification: submodule
  status/diff assertion over the wave PRs' path lists.
- **AC-GATE-5** Given the close of phase 24, when the closeout
  audit is read, then every AC-* above and every table row maps
  to evidence (test/self-test output, CLI probe, CI/PR record, or
  an honest `simulated`/`unavailable` record for an unrun live
  leg) and zero criteria/rows are unmapped. Verification: audit
  mapping file assertion.

## The v6 twenty — per-tool contract table (frozen)

Registry suggestion for every row: `kind` as listed (wave 1 `gsd`,
wave 2 `task`, mirroring the estate-code cohort), `coverage:
covered`, `suite_entry: null`, `state_dir: .gsd/<name>`,
`entry_point.type: code`. `done_check` below is the exact
registry text (AC-REG-1); `<u>` = name with `-`→`_`. Every shape
is `INPUT -> OUTPUT -> EXIT`, exit `0` clean / `1` findings / `2`
usage-malformed (AC-CODE-2).

| # | name | wave | upstream path | script path | test path | INPUT -> OUTPUT -> EXIT shape | kind | done_check |
|---|---|---|---|---|---|---|---|---|
| 1 | planning-stats | 1 | `gsd-core/skills/gsd-stats` | `omp-plugin/scripts/planning_stats.py` | `tests/test_planning_stats.py` | `--root <repo>` (`.planning/` tree; optional `--commits-file` JSON) -> sorted JSON `{phases:{total,complete,pending},plans:{total,done},requirements:{total,checked},git:{commits,first,last}\|null,timeline:{first,last}\|null}` -> 0 counts emitted; 1 findings (missing `ROADMAP.md`/`STATE.md`, dangling phase dir); 2 usage/missing root | gsd | `planning_stats.py --self-test exits 0 on a clean tempfile planning tree; tests/test_planning_stats.py passes (0/1/2 exits pinned)` |
| 2 | progress-report | 1 | `gsd-core/skills/gsd-progress` | `omp-plugin/scripts/progress_report.py` | `tests/test_progress_report.py` | `--root <repo>` (`STATE.md`/`ROADMAP.md`/`phases/`) -> `{completed:[],in_progress:[],next:{phase,action}\|null,blockers:[]}` -> 0 report emitted, no blockers; 1 blockers present or stale/missing state files; 2 usage | gsd | `progress_report.py --self-test exits 0 on a clean tempfile tree and names the next phase; tests/test_progress_report.py passes` |
| 3 | nyquist-gap-audit | 1 | `gsd-core/skills/gsd-validate-phase` | `omp-plugin/scripts/nyquist_gap_audit.py` | `tests/test_nyquist_gap_audit.py` | `--phase-dir <dir>` (`PLAN`/`SUMMARY`/`VALIDATION`/`UAT` artifacts) -> `{phase,checks:[{id,state:covered\|gap\|unproven,evidence:[]}],gaps:[]}` -> 0 no gaps (state A); 1 gaps/unproven (states B/C gaps listed); 2 usage/missing phase dir | gsd | `nyquist_gap_audit.py --self-test exits 0 on a fully-evidenced fixture phase and 1 on a gap fixture; tests/test_nyquist_gap_audit.py passes` |
| 4 | workflow-forensics | 1 | `gsd-core/skills/gsd-forensics` | `omp-plugin/scripts/workflow_forensics.py` | `tests/test_workflow_forensics.py` | `--root <repo>` (+ optional `--events-file` JSON event/log fixture) -> `{anomalies:[{code,path,detail}],diagnosis:[]}` over git-history-shaped events + `.planning/` artifacts -> 0 no anomalies; 1 anomalies listed; 2 usage/malformed events | gsd | `workflow_forensics.py --self-test exits 0 on a clean fixture and names the seeded anomaly; tests/test_workflow_forensics.py passes` |
| 5 | thread-store | 1 | `gsd-core/skills/gsd-thread` | `omp-plugin/scripts/thread_store.py` | `tests/test_thread_store.py` | `--root <repo>` (thread records under `.planning/threads/`) -> `{threads:[{slug,title,status,updated}],counts:{open,resolved}}` -> 0 all records valid; 1 broken record (bad frontmatter, missing slug/status, dangling ref); 2 usage. Read/validate leg only; upstream create/close interactivity stays host-side | gsd | `thread_store.py --self-test exits 0 on a clean tempfile threads tree; tests/test_thread_store.py passes` |
| 6 | handoff-packet | 1 | `gsd-core/skills/gsd-pause-work` | `omp-plugin/scripts/handoff_packet.py` | `tests/test_handoff_packet.py` | `--root <repo>` (+ optional `--phase N`) (`STATE.md` + phase artifacts) -> packet JSON `{goal,completed:[],remaining:[],decisions:[],artifacts:[],blockers:[]}` -> 0 complete packet emitted; 1 packet emitted with missing sections listed as blockers; 2 usage | gsd | `handoff_packet.py --self-test exits 0 on a complete fixture tree; tests/test_handoff_packet.py passes` |
| 7 | plan-import-check | 1 | `gsd-core/skills/gsd-import` | `omp-plugin/scripts/plan_import_check.py` | `tests/test_plan_import_check.py` | `--plan <file>` (external plan, `.md`/JSON) + `--root <repo>` (decisions in `STATE.md`/`CONTEXT.md`) -> `{conflicts:[{id,plan_ref,decision_ref,detail}],accepted:[]}` -> 0 no conflicts (read-only: writes nothing); 1 conflicts listed; 2 usage/malformed plan | gsd | `plan_import_check.py --self-test exits 0 on a conforming fixture plan and 1 on a seeded conflict; tests/test_plan_import_check.py passes` |
| 8 | docs-ingest-inventory | 1 | `gsd-core/skills/gsd-ingest-docs` | `omp-plugin/scripts/docs_ingest_inventory.py` | `tests/test_docs_ingest_inventory.py` | `--root <docs-root>` (repeatable) -> `{documents:[{path,bytes,sha256,headings:[],links:[]}],counts:{}}` -> 0 inventory emitted, all readable; 1 unreadable file or broken relative link; 2 usage/missing root | gsd | `docs_ingest_inventory.py --self-test exits 0 on a clean tempfile docs tree; tests/test_docs_ingest_inventory.py passes` |
| 9 | codebase-inventory | 1 | `gsd-core/skills/gsd-map-codebase` | `omp-plugin/scripts/codebase_inventory.py` | `tests/test_codebase_inventory.py` | `--root <repo>` -> `{files:[{path,bytes,ext}],by_ext:{},totals:{files,bytes}}` (sorted paths; `.git/` excluded, submodule dirs listed not descended) -> 0 inventory emitted; 1 unreadable path or symlink escaping the root; 2 usage | gsd | `codebase_inventory.py --self-test exits 0 on a clean tempfile tree with exact counts; tests/test_codebase_inventory.py passes` |
| 10 | milestone-close-check | 1 | `gsd-core/skills/gsd-complete-milestone` | `omp-plugin/scripts/milestone_close_check.py` | `tests/test_milestone_close_check.py` | `--root <repo>` (`.planning/` `ROADMAP`/`STATE`/`phases/`) -> `{phases:[{num,status,missing_artifacts:[]}],ready:bool,blockers:[]}` -> 0 ready (all milestone phases complete with required artifacts); 1 not ready, blockers listed; 2 usage | gsd | `milestone_close_check.py --self-test exits 0 on a complete fixture milestone and 1 on an incomplete one; tests/test_milestone_close_check.py passes` |
| 11 | pstack-docs-check | 2 | `plugins/scripts/check-pstack-docs.mjs` | `omp-plugin/scripts/pstack_docs_check.py` | `tests/test_pstack_docs_check.py` | `--root <plugins-root>` (pstack `docs/`/`skills/` tree) -> `{findings:[{id,path,detail}],counts:{by_id:{}}}` (named doc/skill refs resolve; inventories complete) -> 0 no findings; 1 dangling-ref/incomplete-inventory findings; 2 usage | task | `pstack_docs_check.py --self-test exits 0 on a clean fixture tree and names the seeded dangling ref; tests/test_pstack_docs_check.py passes` |
| 12 | new-plugin-pr-check | 2 | `plugins/scripts/check-new-plugin-pr.mjs` | `omp-plugin/scripts/new_plugin_pr_check.py` | `tests/test_new_plugin_pr_check.py` | PR fixture JSON `{name,source,files:[],manifest:{}}` (+ optional `--root`) -> `{qualifies:bool,reasons:[]}` (name shape, allowed files, blocked manifest keys/folders per upstream `.mjs`) -> 0 qualifies; 1 reasons listed; 2 malformed fixture | task | `new_plugin_pr_check.py --self-test exits 0 on a qualifying fixture and 1 with reasons on a blocked one; tests/test_new_plugin_pr_check.py passes` |
| 13 | marketplace-inventory | 2 | `plugins/scripts/validate-plugins.mjs` (+ `plugins/README.md`) | `omp-plugin/scripts/marketplace_inventory.py` | `tests/test_marketplace_inventory.py` | `--root <plugins-root>` (`.cursor-plugin/marketplace.json`, per-plugin `.cursor-plugin/plugin.json`, checked structurally against the `plugins/schemas/*.schema.json` shape — stdlib validator, no `ajv`) -> `{marketplace:{plugins:[]},results:[{path,valid,errors:[]}],counts:{}}` -> 0 all manifests present+valid; 1 missing/invalid manifest or schema error; 2 usage | task | `marketplace_inventory.py --self-test exits 0 on a valid fixture marketplace and names the seeded missing field; tests/test_marketplace_inventory.py passes` |
| 14 | orchestrate-plan-check | 2 | `plugins/orchestrate/skills/orchestrate` | `omp-plugin/scripts/orchestrate_plan_check.py` | `tests/test_orchestrate_plan_check.py` | `--root <orchestrate-root>` (adapter tree) -> `{adapters:[{name,contract:{stdin,stdout,exit_codes}}],findings:[{id,path,detail}]}` -> 0 every adapter advertises the full stdin/stdout/exit contract; 1 missing-contract findings; 2 usage | task | `orchestrate_plan_check.py --self-test exits 0 on a complete fixture adapter set; tests/test_orchestrate_plan_check.py passes` |
| 15 | merge-conflict-scan | 2 | `plugins/cursor-team-kit/skills/fix-merge-conflicts` | `omp-plugin/scripts/merge_conflict_scan.py` | `tests/test_merge_conflict_scan.py` | `--root <repo>` live mode (`git status --porcelain` unmerged paths) or `--porcelain-file <fixture>` + working-tree scan for `<<<<<<<` markers -> `{unmerged:[],conflict_markers:[{path,line}],counts:{}}` -> 0 no unmerged paths and no markers; 1 any unmerged path or marker; 2 usage/not-a-repo/bad fixture | task | `merge_conflict_scan.py --self-test exits 0 on a clean fixture (porcelain file + tree) and 1 on seeded markers; tests/test_merge_conflict_scan.py passes` |
| 16 | pr-tidy-check | 2 | `plugins/cursor-team-kit/skills/make-pr-easy-to-review` | `omp-plugin/scripts/pr_tidy_check.py` | `tests/test_pr_tidy_check.py` | `--input <fixture.json>` `{title,body,files:[{path,added,deleted}]}` -> `{findings:[{id,severity,summary}],counts:{}}` (blockers: diff/file-count ceiling, generated-only diff, missing test-file change alongside source change) -> 0 no blocker findings; 1 blockers listed; 2 malformed fixture | task | `pr_tidy_check.py --self-test exits 0 on a tidy fixture PR and 1 on a seeded oversized one; tests/test_pr_tidy_check.py passes` |
| 17 | bench-claim-check | 2 | `plugins/pstack/skills/benchmark-checklist` | `omp-plugin/scripts/bench_claim_check.py` | `tests/test_bench_claim_check.py` | `--claims <file>` (benchmark claims doc) + `--root <repo>` (evidence paths) -> `{claims:[{text,evidence_path\|null,status:evidenced\|unproven}],counts:{}}` -> 0 every claim evidenced by an existing artifact; 1 unproven/dangling claims; 2 usage | task | `bench_claim_check.py --self-test exits 0 when every fixture claim has evidence and 1 when one dangles; tests/test_bench_claim_check.py passes` |
| 18 | verification-map-check | 2 | `plugins/pstack/skills/create-verification-skill` | `omp-plugin/scripts/verification_map_check.py` | `tests/test_verification_map_check.py` | `--root <skills-root>` (verification-skill tree) -> `{entries:[{skill,has_trigger,has_evidence_rule,has_done_check}],gaps:[{skill,missing:[]}]}` -> 0 every entry complete; 1 gaps listed; 2 usage | task | `verification_map_check.py --self-test exits 0 on a complete fixture map and 1 on a seeded gap; tests/test_verification_map_check.py passes` |
| 19 | work-digest | 2 | `plugins/cursor-team-kit/skills/what-did-i-get-done` | `omp-plugin/scripts/work_digest.py` | `tests/test_work_digest.py` | `--events-file <fixture.json>` (commit-shaped `{sha,date,subject,files:[]}` list; live `git log` leg stays host-side behind the same shape) -> `{completed:[],changed_files:[],by_day:{}}` (sorted, deterministic) -> 0 digest emitted over a non-empty range; 1 findings (empty range — nothing to digest); 2 usage/malformed events | task | `work_digest.py --self-test exits 0 on a fixture event range with exact digest contents; tests/test_work_digest.py passes` |
| 20 | blast-radius-scan | 2 | `plugins/pstack/skills/blast-radius` | `omp-plugin/scripts/blast_radius_scan.py` | `tests/test_blast_radius_scan.py` | `--root <repo>` + `--changed <file>` (changed paths, one per line) -> `{changed:[],affected:[{path,via,depth}],counts:{}}` (text/import reference graph over the tree) -> 0 scan complete, no dangling references; 1 findings (changed path absent from tree, unreadable file, dangling ref); 2 usage | task | `blast_radius_scan.py --self-test exits 0 on a fixture tree with the exact affected set; tests/test_blast_radius_scan.py passes` |

## Non-negotiable honesty rules (all phases)

- NEVER fake a pass: no script `--self-test`, test, gate, or review
  is recorded as passed/live/5/5 unless it actually ran and was
  observed in that phase's evidence. Host legs (live `git log` in
  `work-digest`, live porcelain in `merge-conflict-scan`) are
  `simulated`/`unavailable` when the host leg is absent — the
  fixture-file mode is the proven leg in CI.
- IDs stable: AC-* IDs and the twenty's names/order in this file are
  stable for the milestone; a change is amended by superseding text
  under the same ID with a `CONTEXT.md` HITL note, never renumbered
  or silently re-selected.
- Read-only upstreams: no v6 artifact edits or copies any file under
  `gsd-core/` or `plugins/`; tools read them and write only estate
  paths (`omp-plugin/scripts/`, `tests/`, registry, docs) plus
  `.gsd/<name>/` run state.
