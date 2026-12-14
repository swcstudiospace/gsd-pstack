# Phase 21: Milestone v6 — AUDIT-EVIDENCE

Distilled evidence for the frozen v6 selection (`CONTEXT.md`, same
directory). Provenance rule: lane outputs from the original audit are NOT
available to this file, so no lane quote is reproduced or fabricated.
Every count below was re-derived read-only at commissioning; anything
carried from the commissioning brief rather than re-derived is labelled
**briefed**.

Re-derivation commands (read-only, repo root):

- `git rev-parse HEAD` → `d1af2b5fc88dcffec12710adf98aeb704adbdb5a`;
  `git branch --show-current` → `feat/core-v6-subcommands`;
  `git tag --list v5.0.0` → `v5.0.0`;
  `git log -1 --oneline` → `d1af2b5 chore(release): cut Core v5.0.0 … (#55)`.
- `ls -1 gsd-core/skills | wc -l` → **73**.
- `grep -c '"name":' omp-plugin/registry/tools.json` → **42**;
  `grep -c '"coverage": "covered"' …` → 23, `"ww-task"` → 13,
  `"type": "code"` → 9, `"type": "contract"` → 33,
  `"kind": "gsd"` → 21, `"swarm"` → 1, `"task"` → 20,
  `'"suite_entry": null'` → 18;
  `grep -o '"coverage": "[a-z-]*"' omp-plugin/registry/tools.json | sort | uniq -c`
  → covered 23 / host-conditional 5 / refuse-when-absent 1 / ww-task 13.
- `ls -1d plugins/*/skills/*/ | wc -l` → **107**, with per-plugin counts
  from `for d in plugins/*/skills; do ls -1d $d/*/ | wc -l; done`.
- Upstream existence for every frozen path: `ls -1d ...>` — all 20 upstream paths in the frozen table exist (the one miss,
`gsd-core/skills/gsd-milestone-closeout-audit`, is why
`milestone-close-check` maps to the existing
`gsd-core/skills/gsd-complete-milestone` instead).

## GSD coverage: 25 / 12 / 36 of 73 pairs

- Denominator re-derived: **73** skill pairs under `gsd-core/skills/`
  (one per `gsd-*` directory).
- Split **briefed** (sums to the re-derived denominator, 25+12+36=73):
  **25 covered / 12 partial / 36 uncovered**. The per-pair lane
  classification behind the split is not reproduced here because the
  lane outputs are unavailable; only the totals and their sum are
  carried, labelled briefed. Re-running the audit is the way to refresh
  the per-pair split — do not treat this file as that refresh.
- Interpretation used for selection: the 36 uncovered are the v6 source
  pool; only uncovered pairs whose upstream behaviour is a deterministic,
  fixture-checkable read were eligible under `depth=all_code`.

### Ranked top-15 (GSD-derived candidates)

Ranks 1–10 are the frozen wave-1 selection, in selection order. Ranks
11–15 are the next deterministic-check candidates, recorded as deferred
(not selected for v6); their upstream paths exist (`ls` verified for
11–15's neighbours in the same listing).

| rank | tool | upstream path | disposition |
|------|------|---------------|-------------|
| 1 | planning-stats | `gsd-core/skills/gsd-stats` | wave 1, frozen |
| 2 | progress-report | `gsd-core/skills/gsd-progress` | wave 1, frozen |
| 3 | nyquist-gap-audit | `gsd-core/skills/gsd-validate-phase` | wave 1, frozen |
| 4 | workflow-forensics | `gsd-core/skills/gsd-forensics` | wave 1, frozen |
| 5 | thread-store | `gsd-core/skills/gsd-thread` | wave 1, frozen |
| 6 | handoff-packet | `gsd-core/skills/gsd-pause-work` | wave 1, frozen |
| 7 | plan-import-check | `gsd-core/skills/gsd-import` | wave 1, frozen |
| 8 | docs-ingest-inventory | `gsd-core/skills/gsd-ingest-docs` | wave 1, frozen |
| 9 | codebase-inventory | `gsd-core/skills/gsd-map-codebase` | wave 1, frozen |
| 10 | milestone-close-check | `gsd-core/skills/gsd-complete-milestone` | wave 1, frozen |
| 11 | planning-health-audit | `gsd-core/skills/gsd-health` | deferred (near-duplicate risk vs existing `planning_health.py`) |
| 12 | milestone-audit-check | `gsd-core/skills/gsd-audit-milestone` | deferred |
| 13 | eval-coverage-check | `gsd-core/skills/gsd-eval-review` | deferred |
| 14 | uat-gap-audit | `gsd-core/skills/gsd-audit-uat` | deferred (adjacent to existing `verify-uat`) |
| 15 | graph-inventory | `gsd-core/skills/gsd-graphify` | deferred (adjacent to existing `graphify_lite.py`) |

## Plugins coverage map

Re-derived skill-directory counts per plugin (`plugins/<name>/skills/`):

| plugin | skill dirs |
|--------|-----------:|
| advisor | 1 |
| agent-compatibility | 1 |
| cli-for-agent | 1 |
| continual-learning | 1 |
| create-plugin | 2 |
| cursor-sdk | 1 |
| cursor-team-kit | 18 |
| docs-canvas | 1 |
| dyl-stack | 5 |
| grok-voice | 4 |
| orchestrate | 1 |
| origin-apps | 2 |
| pr-review-canvas | 1 |
| pstack | 60 |
| ralph-loop | 3 |
| teaching | 2 |
| thermos | 3 |
| **total** | **107** |

Notes: `plugins/harness/` has no `skills/` directory (verified:
`ls plugins/harness/skills` → absent); its harness-tree generator lives
at `plugins/scripts/generate-pstack-harness-trees.mjs`. The three
top-level checker scripts used as wave-2 upstreams also exist:
`plugins/scripts/check-pstack-docs.mjs`,
`plugins/scripts/check-new-plugin-pr.mjs`,
`plugins/scripts/validate-plugins.mjs` (all `ls`-verified). The pool is
dominated by `pstack` (60) and `cursor-team-kit` (18); wave-2 picks one
deterministic checker/inventory per upstream so no plugin skill is
duplicated.

### Ranked top-15 (plugin-derived candidates)

Ranks 1–10 are the frozen wave-2 selection, in selection order. Ranks
11–15 are deferred next candidates.

| rank | tool | upstream path | disposition |
|------|------|---------------|-------------|
| 1 | pstack-docs-check | `plugins/scripts/check-pstack-docs.mjs` | wave 2, frozen |
| 2 | new-plugin-pr-check | `plugins/scripts/check-new-plugin-pr.mjs` | wave 2, frozen |
| 3 | marketplace-inventory | `plugins/scripts/validate-plugins.mjs` (+ `plugins/README.md`) | wave 2, frozen |
| 4 | orchestrate-plan-check | `plugins/orchestrate/skills/orchestrate` | wave 2, frozen |
| 5 | merge-conflict-scan | `plugins/cursor-team-kit/skills/fix-merge-conflicts` | wave 2, frozen |
| 6 | pr-tidy-check | `plugins/cursor-team-kit/skills/make-pr-easy-to-review` | wave 2, frozen |
| 7 | bench-claim-check | `plugins/pstack/skills/benchmark-checklist` | wave 2, frozen |
| 8 | verification-map-check | `plugins/pstack/skills/create-verification-skill` | wave 2, frozen |
| 9 | work-digest | `plugins/cursor-team-kit/skills/what-did-i-get-done` | wave 2, frozen |
| 10 | blast-radius-scan | `plugins/pstack/skills/blast-radius` | wave 2, frozen |
| 11 | smoke-leg-check | `plugins/cursor-team-kit/skills/run-smoke-tests` | deferred |
| 12 | compiler-error-scan | `plugins/cursor-team-kit/skills/check-compiler-errors` | deferred |
| 13 | verify-claim-check | `plugins/cursor-team-kit/skills/verify-this` | deferred |
| 14 | plugin-submission-check | `plugins/create-plugin/skills/review-plugin-submission` | deferred (adjacent to new-plugin-pr-check) |
| 15 | agent-compat-check | `plugins/agent-compatibility/skills/check-agent-compatibility` | deferred |

## Registry landing contract — checklist

Verified against `omp-plugin/registry/tools.json` (42 records; mirror
existing code-tool records such as `ralph-milestone`, first record):

- [ ] Fields present: `name`, `kind` (`gsd|swarm|task`), `suite_entry`
  (string|null, unique across the registry), `workflow`, `subagent`,
  `termination`, `failure`, `skills[]`, `cues` (`[[regex, weight]]`),
  `verification{playbooks[], artefacts[], done_check, ww_task}`,
  `coverage` (`covered|ww-task|host-conditional|refuse-when-absent`),
  `entry_point{type, ref}`, `state_dir` = `.gsd/<name>`.
- [ ] `covered` ⇒ `ww_task` is null and ≥1 verification leg (playbook,
  or the executable done_check leg for estate code tools).
- [ ] Estate code-tool form for all v6 records: `suite_entry: null`,
  `entry_point: {type: code, ref: omp-plugin/scripts/<name_with_underscores>.py}`,
  `coverage: covered`,
  `verification.artefacts: [.gsd/<name>/state.json]`, `done_check` =
  script exits 0 on a clean fixture + unittests pass.
- [ ] JSON keys alphabetical, indent 2 (registry-wide convention).
- [ ] Cues do not flip the frozen selection corpus
  (`tests/test_selection_corpus.py`; ci-ship case in
  `tests/test_runner.py`).
- [ ] Pin sites updated in the same PR as the count change (below).

### The 5 pin sites (+1 prose site)

Registry count 42→52 at the wave-1 PR, 52→62 at the wave-2 PR. Test
assertions (verified by grep for `42` in each file at commissioning):

1. `tests/test_tool_registry.py:68` — `len(data["tools"]) == 42`
2. `tests/test_tool_registry.py:73` — `len(by_name) == 42` (`test_real_registry_validates_clean_with_42_tools`, line 65)
3. `tests/test_catalogue_conformance.py:98` — `len(ENTRIES) == 42` (`test_exactly_42_entries_with_unique_names`, line 97)
4. `tests/test_catalogue_conformance.py:105` — `len(loaded["tools"]) == 42`
5. `tests/test_ralph_milestone_tool.py:500` — `len(names) == 42` (`test_registry_42_names_and_flagship_entry_declares_legs`, line 493)

Prose site (not an assertion): `omp-plugin/skills/gsd-poteto/SKILL.md:120`
— "one of the 42 tools registered in `omp-plugin/registry/tools.json`".

## Deliberately rejected (do not re-add without a new audit)

- **ci-loop-plan** — duplicate of **ci-ship**. `ci-ship` is already a
  registry record (`omp-plugin/registry/tools.json:113`, kind `task`);
  the upstream `plugins/cursor-team-kit/skills/loop-on-ci` is the same
  loop-until-CI-green behaviour. One leg, one tool.
- **harness-tree-plan** — duplicate of **harness-drift**. `harness-drift`
  is already a registry record (`tools.json:1032`, estate code at
  `omp-plugin/scripts/harness_drift.py`, `suite_entry: null`); the
  upstream `plugins/scripts/generate-pstack-harness-trees.mjs` feeds the
  same drift comparison. Generating trees is an input to the existing
  leg, not a new tool.
- **ultraplan** (`gsd-core/skills/gsd-ultraplan-phase`) — offloads
  planning to an external cloud service and imports the result back
  interactively. External + interactive: no deterministic stdlib fixture
  leg under `depth=all_code`; at best host-conditional, not `covered`.
- **review** (`gsd-review`, `gsd-review-backlog`,
  `gsd-plan-review-convergence`, cross-AI review) — depends on external
  AI CLIs and human judgement. Refuse-when-absent / host-conditional at
  most; never a covered estate checker, and Greptile review already owns
  that gate in the landing flow.
- **mempalace** (`gsd-mempalace-capture`, `gsd-mempalace-recall`) — requires
  the host MemPalace memory service. Host-conditional by construction;
  the estate host path already lives in
  `omp-plugin/scripts/memory_bridge.py`. No new covered leg.
- **surface** (`gsd-surface`) — toggles which skills are surfaced in the
  host profile. Pure host-configuration mutation; estate-local
  bookkeeping, not an upstream leg that a fixture can verify.
- **update** (`gsd-update`) — self-updates the installed estate. Mutates
  the installation (supply-chain sensitive), conflicts with read-only
  submodules and pinned canon; out of scope for v6 tools.
- **config** (`gsd-config`, `gsd-settings`) — interactive host
  configuration. Same class as `surface`: host mutation with no
  deterministic, fixture-checkable core.
- **ns-\*** (`gsd-ns-context`, `gsd-ns-ideate`, `gsd-ns-manage`,
  `gsd-ns-project`, `gsd-ns-review`, `gsd-ns-workflow`) — namespace
  aggregator entrypoints that dispatch to their child skills. Registering
  an aggregator duplicates its children and adds no new leg; dispatch
  already routes to the concrete tool.

## What this file does not claim

- No lane quotes, per-pair classifications, or per-skill plugin verdicts
  beyond the counts and existence checks re-derived above.
- Tracker contents (Linear SPE-48751 + SPE-48752..755, Notion v6 page)
  are briefed identifiers from `CONTEXT.md`, not re-read here.
