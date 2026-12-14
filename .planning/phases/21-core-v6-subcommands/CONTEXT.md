# Phase 21: Milestone v6 — CONTEXT (commissioning record)

Milestone: v6 (phases 21–24). This file is the commissioning record for
phase 21: the locked HITL decisions, the ground truth it starts from, the
hard constraints, and the frozen v6 selection. It commissions new work; it
does not re-execute any completed phase. Evidence behind the selection is
distilled in `AUDIT-EVIDENCE.md` (same directory).

## Ground truth at commissioning

Re-derived read-only at commissioning (commands in `AUDIT-EVIDENCE.md`):

- Repository: `gsd-pstack`; working branch `feat/core-v6-subcommands`,
  based on `main` @ `d1af2b5` (`d1af2b5fc88dcffec12710adf98aeb704adbdb5a`,
  "chore(release): cut Core v5.0.0 — CHANGELOG [5.0.0] from Unreleased,
  version bumps (#55)"). The `v5.0.0` tag exists (`git tag --list v5.0.0`).
  Branch `feat/core-v5-checkpointing` is UNUSED and carries no v6 work.
- Milestones v1–v5 are COMPLETE (phases 1–20) and are not re-executed.
  v5 is the "Core" milestone (phases 16–20; commissioning record at
  `.planning/phases/16-core-v5/CONTEXT.md`).
- Registry: exactly **42 tools** at `omp-plugin/registry/tools.json`
  (re-derived: `grep -c '"name":' omp-plugin/registry/tools.json` → 42).
  Re-derived composition: coverage `covered` 23 / `ww-task` 13 /
  `host-conditional` 5 / `refuse-when-absent` 1; kind `gsd` 21 /
  `swarm` 1 / `task` 20; entry_point `code` 9 / `contract` 33;
  `suite_entry: null` 18.
- Upstreams are read-only submodules (`.gitmodules`):
  - `gsd-core` → `https://github.com/open-gsd/gsd-core.git`, branch `next`.
  - `plugins` → `https://github.com/cursor/plugins.git`, branch `main`.
  `gsd-core/` and `plugins/` are READ-ONLY for v6: no edits land there;
  v6 tools are estate code under `omp-plugin/scripts/` that read them.
- Upstream inventories at commissioning: 73 skill directories under
  `gsd-core/skills/` (`ls -1 gsd-core/skills | wc -l` → 73); 107 skill
  directories under `plugins/*/skills/` (per-plugin map in
  `AUDIT-EVIDENCE.md`).
- Trackers (as briefed at commissioning): Linear **SPE-48751** is the v6
  issue, with sub-issues **SPE-48752..SPE-48755**; a Notion page carries
  the milestone v6 record. (Tracker contents were not re-read by this
  file; the IDs above are the commissioning brief's identifiers.)
- Existing stack, unchanged by v6 except where a HITL decision below says
  otherwise: Python stdlib-only canonical tools; tests via
  `python3 -m unittest discover -s tests`.

## HITL decisions (locked; do not relitigate)

Recorded from the commissioning contract. Every deliverable in phases
22–24 traces to one or more of these decisions.

1. depth: `depth=all_code` — every new tool is an executable Python
   script plus unittests. No contract-only (`entry_point.type: contract`)
   or prose-only tools are added in v6.
2. selection: `selection=evidence_audit` — the 20 tools are selected by
   the evidence audit distilled in `AUDIT-EVIDENCE.md` (coverage counts,
   ranked candidates, deliberate rejections), not by preference.
3. livelegs: `livelegs=allow_host` — host/network legs are allowed where
   a tool genuinely needs them, and report honest
   simulated/unavailable status when the host leg is absent. No tool may
   fake a live leg it did not run.
4. landing: `landing=per_phase_prs` — 21 spec (this phase), 22 wave-1,
   23 wave-2, 24 closeout; each PR lands only at Muse 5/5 review plus a
   green foundation (the repo's existing gate/test baseline). Registry
   count moves 42→52 at the wave-1 PR and 52→62 at the wave-2 PR, with
   the pin sites updated in the same PR (see "Pin sites" below).

## Cannon (build rules for every v6 tool)

- Stdlib-only Python scripts; no new dependencies.
- Sorted, deterministic JSON output (keys alphabetical, indent 2 in the
  registry file).
- Exit codes: `0` clean / `1` findings / `2` usage-malformed.
- `--self-test` with tempfile fixtures, following the established pattern
  in `omp-plugin/scripts/cli_agent_lint.py`, `omp-plugin/scripts/cursor_sdk_scan.py`,
  and `omp-plugin/scripts/roadmap_crud.py`.
- Each new script ships with unittests under `tests/`.

## Registry landing contract (verified against `tools.json`)

Record fields: `name`, `kind` (`gsd|swarm|task`),
`suite_entry` (string|null, unique), `workflow`, `subagent`,
`termination`, `failure`, `skills[]`, `cues` (`[[regex, weight]]`),
`verification{playbooks[], artefacts[], done_check, ww_task}`,
`coverage` (`covered|ww-task|host-conditional|refuse-when-absent`),
`entry_point{type: code|contract, ref}`, `state_dir` = `.gsd/<name>`.

- Contract rules: `covered` ⇒ `ww_task` is null and at least one leg in
  `verification.playbooks` (or an executable `done_check` leg for estate
  code tools); JSON keys alphabetical, indent 2.
- New v6 tools are estate CODE tools: `suite_entry: null`,
  `entry_point: {type: code, ref: omp-plugin/scripts/<name_with_underscores>.py}`,
  `coverage: covered`, `verification.artefacts: [.gsd/<name>/state.json]`,
  `done_check` = script exits 0 on a clean fixture plus its unittests pass
  (mirroring existing code-tool records such as `ralph-milestone` in
  `omp-plugin/registry/tools.json`, whose artefacts are
  `[.gsd/ralph-milestone/state.json]`).
- Cues for new tools must not flip the frozen selection corpus
  (`tests/test_selection_corpus.py`, and the ci-ship case in
  `tests/test_runner.py`): no cue may out-rank the frozen winner on a
  frozen prompt.

## Pin sites (42 → 52 → 62)

Five test assertions hard-pin the registry count at 42, plus one prose
site. Wave-1 PR (phase 22) updates them to 52; wave-2 PR (phase 23) to 62:

- `tests/test_tool_registry.py:68` — `len(data["tools"]) == 42`
- `tests/test_tool_registry.py:73` — `len(by_name) == 42`
- `tests/test_catalogue_conformance.py:98` — `len(ENTRIES) == 42`
- `tests/test_catalogue_conformance.py:105` — `len(loaded["tools"]) == 42`
- `tests/test_ralph_milestone_tool.py:500` — `len(names) == 42`
- Prose (not an assertion): `omp-plugin/skills/gsd-poteto/SKILL.md:120`
  — "one of the 42 tools"; annotated in phase 21 to note the post-v6
  count, and revisited by the wave PRs if the prose is re-pinned then.

## Frozen selection: the v6 twenty (locked)

Exactly these 20 names, in this selection order. Wave 1 (phase 22) lands
the first 10 (GSD-derived); wave 2 (phase 23) lands the next 10
(plugin-derived). Every tool is kind `code` (estate): `suite_entry: null`,
`coverage: covered`, `entry_point.ref` =
`omp-plugin/scripts/<name_with_underscores>.py` under the registry
contract above. Upstream paths were verified to exist read-only at
commissioning (`ls` — see `AUDIT-EVIDENCE.md`).

| # | name | wave | upstream path | kind |
|---|------|------|---------------|------|
| 1 | planning-stats | 1 | `gsd-core/skills/gsd-stats` | code |
| 2 | progress-report | 1 | `gsd-core/skills/gsd-progress` | code |
| 3 | nyquist-gap-audit | 1 | `gsd-core/skills/gsd-validate-phase` | code |
| 4 | workflow-forensics | 1 | `gsd-core/skills/gsd-forensics` | code |
| 5 | thread-store | 1 | `gsd-core/skills/gsd-thread` | code |
| 6 | handoff-packet | 1 | `gsd-core/skills/gsd-pause-work` | code |
| 7 | plan-import-check | 1 | `gsd-core/skills/gsd-import` | code |
| 8 | docs-ingest-inventory | 1 | `gsd-core/skills/gsd-ingest-docs` | code |
| 9 | codebase-inventory | 1 | `gsd-core/skills/gsd-map-codebase` | code |
| 10 | milestone-close-check | 1 | `gsd-core/skills/gsd-complete-milestone` | code |
| 11 | pstack-docs-check | 2 | `plugins/scripts/check-pstack-docs.mjs` | code |
| 12 | new-plugin-pr-check | 2 | `plugins/scripts/check-new-plugin-pr.mjs` | code |
| 13 | marketplace-inventory | 2 | `plugins/scripts/validate-plugins.mjs` (+ `plugins/README.md`) | code |
| 14 | orchestrate-plan-check | 2 | `plugins/orchestrate/skills/orchestrate` | code |
| 15 | merge-conflict-scan | 2 | `plugins/cursor-team-kit/skills/fix-merge-conflicts` | code |
| 16 | pr-tidy-check | 2 | `plugins/cursor-team-kit/skills/make-pr-easy-to-review` | code |
| 17 | bench-claim-check | 2 | `plugins/pstack/skills/benchmark-checklist` | code |
| 18 | verification-map-check | 2 | `plugins/pstack/skills/create-verification-skill` | code |
| 19 | work-digest | 2 | `plugins/cursor-team-kit/skills/what-did-i-get-done` | code |
| 20 | blast-radius-scan | 2 | `plugins/pstack/skills/blast-radius` | code |

Deliberately rejected candidates (duplicates and non-checkable
upstreams) are listed with reasons in `AUDIT-EVIDENCE.md`; none of them
enters the twenty without a new evidence audit and a HITL change.

## Out of scope for v6

- Any edit under `gsd-core/` or `plugins/` (read-only submodules).
- Contract-only or prose-only new tools (`depth=all_code`).
- Re-selecting, reordering, or renumbering the frozen twenty above.
- Flipping frozen selection-corpus expectations to fit new cues.
