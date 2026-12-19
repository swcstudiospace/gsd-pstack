# Phase 71 context: skill cross-reference chains

Goal: a declarative cross-reference layer that maps a subcommand
(`/gsd-poteto` registry tool) to Superpowers and Cursor-plugin skills and the
pstack workbook it calls after them, so a new skill is adopted by adding a
manifest entry rather than editing control flow.

Planner graph `ut-852479e384-063e271b` (Linear SPE-51966..51973). HITL
answers: q1 Muse bypass = temporary required-check removal; q2 sync targets =
existing (Linear SPE + Notion Agent Task Graph). Non-blocking defaults: one
PR per phase, squash merge.

## Repo facts (inspection)

- Registry tools: `omp-plugin/registry/tools.json` (79 tools); each has
  `skills` (Cursor-plugin skill names/paths) and `verification.playbooks`
  (pstack workbook paths).
- Superpowers overlay: `omp-plugin/registry/superpowers.json` +
  `superpowers_overlay.py` (v16): worker skills (`attach` + `always`),
  orchestrator `flow`, `precedence`, `check`.
- Fan-out briefs: `fanout_dispatch._render_assignment`; runner work order:
  `runner._work_order` (`skills: tool["skills"]`).
- Cursor skill names resolve to `plugins/*/skills/<name>/SKILL.md` or
  `gsd-core/skills/<name>/SKILL.md`; two names are duplicated across plugins
  (pr-review-canvas, thermo-nuclear-code-quality-review) -> ambiguity must
  error, never guess.

## Decisions

- One manifest `omp-plugin/registry/skill-chains.json` + one `skill_chains.py`
  (stdlib only): `check`, `resolve`, `run`, `--self-test`; strict schema,
  unknown keys rejected, findings name the entry.
- Strict resolution: `superpowers:<id>` must be a worker skill in the overlay
  and a file in the pack; `cursor:<name|path>` must resolve to exactly one
  file inside the repo.
- Exit codes: 0 ok/partial, 1 manifest findings, 2 usage, 3 skill failure,
  4 workbook failure, 5 verification gate, 6 chain cycle/depth.
- `verification_participating: true` cannot be `degrade`; `degrade` records a
  skip and returns `partial`. `expected_output` is asserted at run time so a
  skill that "succeeds" with no declared output fails (EXIT_SKILL).
- Static cycle/depth checks in `check`; runtime backstop in `run` (`_expand`).
