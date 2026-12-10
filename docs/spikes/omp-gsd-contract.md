# Spike: Omp registration + GSD-Core autonomous contract

Evidence for n1.2, n1.3, n1.6. Read-only inventory; no behavior changed.

## Omp command registration (observed)

- Skills live at `~/.agents/skills/<name>/SKILL.md` with frontmatter
  `name:` + `description:`. Example: `~/.agents/skills/gsd-autonomous/SKILL.md`
  (7.7K, frontmatter `name: gsd-autonomous`).
- Invocation: `/skill:<name>` (SKILL.md line 5: `Invoke with /skill:gsd-autonomous`).
  Command alias files mirror at `gsd-core/commands/gsd/<name>.md` with frontmatter
  `name: gsd:<name>, description, argument-hint, effort, allowed-tools, requires`.
- Omp plugin surface in this session: `skill://<name>` reads, `manage_skill`
  writes `~/.omp/agent/managed-skills` (not used here — repo-owned skill instead).
- No Omp plugin manifest fields beyond SKILL.md frontmatter were found in the
  working repo; registration = directory + SKILL.md + installer symlink.

## GSD-Core /gsd-autonomous contract (observed)

- Command: `gsd-core/commands/gsd/autonomous.md` → delegates to
  `gsd-core/workflows/autonomous.md` (901 lines).
- Flags: `--from N --to N --only N --interactive --converge/--cross-ai`
  (+ reviewer passthrough, `--max-cycles N`).
- Steps: initialize (milestone-op query) → discover_phases (roadmap.get-phase,
  deferred-verification map, skip-complete) → pstack gate §4 (bypass via
  `ULTRATHINK_PSTACK=0`) → execute_phase loop (discuss → plan → execute,
  STATE.md append-only after each).
- Empty state exits clean (`COMPLETE`, nothing to do). No milestone → error
  directing to `/gsd:new-milestone`.

## Muse /gsd-poteto parity gaps (n1.6)

No Muse reference implementation exists anywhere in the working repo
(searched `.planning`, `docs`, `claude-ultrathink`; absent). Treat as
untrusted/absent, not as a diff source. Known Cursor-isms in pstack that Omp
must NOT inherit, all observed in
`plugins/pstack/skills/poteto-mode/SKILL.md` + `worker.md`:

| Cursor-ism | Omp equivalent (used in omp-plugin/) |
|---|---|
| `subagent_type: "poteto-agent"` | `task` with `solutionSpace` |
| `run_in_background: true` | `workpool()` + `wait` tool |
| model slugs (`claude-opus-5-5-xhigh-fast`, Fable/Gemini seats) | Omp model/effort on the worker; no local model file |
| `/deslop` from `cursor-team-kit` | project check script (`bash -n`, CI workflow) |
| `/setup-pstack` writing `~/.cursor/rules/pstack-models.mdc` | `install.sh` linking into `~/.agents/skills` |
| `AskUserQuestion` | `ask` (single HTML form) |

Decision: thin Omp adapter only (worker-omp.md, routing tables); zero copied
workbook content; upstream referenced by submodule-relative path.
