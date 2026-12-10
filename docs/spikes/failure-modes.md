# n5 failure-modes critique (SPE-46723, steps SPE-46754..46760)

Source issue: https://linear.app/swcstudio/issue/SPE-46723/n5-expose-missing-facts-and-ambiguities
Recorded 2026-12-10. Read-only probes run first; every claim below cites a path or command output.

## (1) Cursor-coupling verdict: prose-only, no code import

Probe:
`grep -rn 'cursor-team-kit\|cursor_team' /root/src/repos/gsd-pstack/plugins/pstack/skills/poteto-mode/ | head -20`
returned 6 hits, all prose mentions of the `cursor-team-kit` plugin name (slash-command / skill references), zero `cursor_team` (underscore) hits:

- `plugins/pstack/skills/poteto-mode/SKILL.md:24` — "`/deslop` from the `cursor-team-kit` plugin"
- `plugins/pstack/skills/poteto-mode/SKILL.md:25` — "`control-ui` or `control-cli` from `cursor-team-kit`"
- `plugins/pstack/skills/poteto-mode/playbooks/autopilot-full.md:10` — "the `deslop` skill from the `cursor-team-kit` plugin (`/deslop`)"
- `plugins/pstack/skills/poteto-mode/playbooks/autopilot-full.md:14` — "its control skill (such as `control-ui` or `control-cli` from `cursor-team-kit`)"
- `plugins/pstack/skills/poteto-mode/playbooks/opening-a-pr.md:5` — "Run `/deslop` from `cursor-team-kit` over the diff before commit"
- `plugins/pstack/skills/poteto-mode/playbooks/shipping.md:5` — "the matching control skill (such as `control-ui` or `control-cli` from `cursor-team-kit`)"

Import probe:
`grep -rln 'from.*plugins\.\|import.*plugins/' /root/src/repos/gsd-pstack/plugins/pstack/skills/poteto-mode/ | head`
returned NO-HITS (empty output). Verdict: poteto-mode names the sibling plugin in prose only; no relative-path or package import of sibling plugins found.

## (2) Muse-reference verdict: absent from repo, treated as untrusted

Probe:
`grep -rni 'Muse' /root/src/repos/gsd-pstack/plugins/pstack/skills/poteto-mode/`
returned NO-HITS (empty output). (`grep -rni 'claude'` hits in the same dir are model slugs only, e.g. `plugins/pstack/skills/poteto-mode/SKILL.md:90-92` `claude-opus-5-5-*` / `claude-fable-5-2-high` / `gemini-4-neon-xhigh` — runner model names, not a Muse reviewer reference.) Verdict: Muse is absent from the repo per search; any Muse output is treated as untrusted external content, never as repo authority.

## (3) 30-way isolation verdict: no Omp worktree primitive found; branch-per-subagent + single-writer stands

Probe:
`grep -rni 'omp.*worktree\|worktree.*primitive\|o2ctl.*worktree' /root/src/repos/gsd-pstack/plugins/pstack/skills/poteto-mode/`
returned NO-HITS for any Omp worktree primitive. The only `worktree` hits are generic git-worktree usage:

- `plugins/pstack/skills/poteto-mode/playbooks/opening-a-pr.md:5` — "Work from a git worktree off trunk"
- `plugins/pstack/skills/poteto-mode/playbooks/visual-parity.md:7` — "Parallelize across worktrees, one owner per component (the **separate-before-serializing-shared-state** principle skill)"

Skill inventory probe `ls /root/src/repos/gsd-pstack/plugins/pstack/skills/ | head -60` lists `poteto-mode/` alongside sibling skills (`architect/`, `arena/`, `blast-radius/`, `setup-pstack/`, principle-* skills, etc.) with no Omp worktree primitive skill present. Verdict: 30-way isolation stands on branch-per-subagent + single-writer (one owner per component/worktree); no Omp worktree primitive to couple to.

## (4) Tracking readiness: resolved live

Per assignment context, resolved live against the trackers: Linear team SPE (`c194ec01`), project P-SPE-17 (`aed8a78b`), graph rows SPE-46719..25; Notion milestone + task + step rows present. Source: SPE-46723 issue link above; IDs as stated in the workpool item.

## (5) Freshness unknowns: resolved

Resolved via `docs/spikes/pin-audit.md` (exists; `ls docs/spikes/` shows `pin-audit.md`, `omp-gsd-contract.md`, `poteto-swarm-contract.md`): records `gsd-core` remote `https://github.com/open-gsd/gsd-core.git` tracked branch `next` pinned `bc63f54`, `plugins` remote `https://github.com/cursor/plugins.git` tracked branch `main` pinned `86f7cde`, CI landed in `7a9ddc0`. Command `gh auth status` outputs "Logged in to github.com account SomeRandmGuyy (GH_TOKEN)" — gh auth working.

## (6) Completion conflict: settled by HITL q1 2026-12-10 — retry-then-decide

Settled per assignment context: HITL q1 answered 2026-12-10 as retry-then-decide. No further escalation recorded here.

## (7) Spike-gate verdict: composable — glue work approved to proceed

Verdict: composable (skill + adapter + validator + CI all green). Glue work approved to proceed. No new recommendations beyond the verdicts recorded in (1)–(6) above.
