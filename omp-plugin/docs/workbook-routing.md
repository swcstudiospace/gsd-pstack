# Workbook routing (Omp)

Upstream playbooks live under `plugins/pstack/skills/poteto-mode/playbooks/`. Open the matched file there and follow its steps. Nothing from those files is copied here; paths below are the only reference.

Relative from this file (`omp-plugin/docs/`): `../../plugins/pstack/skills/poteto-mode/playbooks/<title>.md`.
Relative from the worker brief (`omp-plugin/skills/gsd-poteto/`): `../../../plugins/pstack/skills/poteto-mode/playbooks/<title>.md`.

## Task shape to playbook path

| Task shape | Upstream playbook path |
|---|---|
| New user-visible behavior or vertical slice | `plugins/pstack/skills/poteto-mode/playbooks/feature.md` |
| Behavior-preserving restructure or cleanup (`refactor` entry) | `plugins/pstack/skills/poteto-mode/playbooks/refactoring.md` |
| Failing behavior with a reproduction | `plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md` |
| Latency, throughput, or resource regression (`perf-issue` entry) | `plugins/pstack/skills/poteto-mode/playbooks/perf-issue.md` |
| Open-ended search over an objective (tune, improve, explore) | `plugins/pstack/skills/poteto-mode/playbooks/hillclimb.md` |
| Open question about how the system behaves (`investigate` entry) | `plugins/pstack/skills/poteto-mode/playbooks/investigation.md` |
| Live-process or production-state diagnosis (`runtime-forensics` entry) | `plugins/pstack/skills/poteto-mode/playbooks/runtime-forensics.md` |
| Post-hoc log, trace, or dump analysis (`trace-forensics` entry) | `plugins/pstack/skills/poteto-mode/playbooks/trace-forensics.md` |
| Throwaway spike to settle a fork in the road | `plugins/pstack/skills/poteto-mode/playbooks/prototype.md` |
| Screen or output must match a reference rendering (`visual-parity` entry) | `plugins/pstack/skills/poteto-mode/playbooks/visual-parity.md` |
| Multi-step effort needing a staged plan first | `plugins/pstack/skills/poteto-mode/playbooks/multi-phase-plan.md` |
| Drafting a new reusable skill (`author-skill` entry) | `plugins/pstack/skills/poteto-mode/playbooks/authoring-a-skill.md` |
| Designing or running a scored evaluation (`design-eval` entry) | `plugins/pstack/skills/poteto-mode/playbooks/eval.md` |
| Watching CI or PR status to green (`watch-pr` entry, watch-only) | `plugins/pstack/skills/poteto-mode/playbooks/babysit.md` |
| Landing a green stack | `plugins/pstack/skills/poteto-mode/playbooks/shipping.md` |
| Opening a pull request | `plugins/pstack/skills/poteto-mode/playbooks/opening-a-pr.md` |
| Resuming interrupted work in this repo | `plugins/pstack/skills/poteto-mode/playbooks/session-pickup.md` |
| Parking work safely mid-flight | `plugins/pstack/skills/poteto-mode/playbooks/pause-safely.md` |
| Reclaiming worktrees after merged or abandoned work | `plugins/pstack/skills/poteto-mode/playbooks/worktree-cleanup.md` |
| Unattended single run to completion | `plugins/pstack/skills/poteto-mode/playbooks/autonomous-run.md` |
| Unattended full-stack run | `plugins/pstack/skills/poteto-mode/playbooks/autopilot-full.md` |
| Unattended stacked change run | `plugins/pstack/skills/poteto-mode/playbooks/autopilot-stack.md` |

Watch-vs-land precedence (per `command-suite.md`): a task that includes landing/merging follows the shipping playbook (ci-ship wins); watch-only follows the babysit playbook.

No listed shape fits, or the work is large, cross-cutting, or unattended: route to the upstream `figure-it-out` skill instead of forcing a playbook.

## Cursor-to-Omp mapping

| Upstream (Cursor) mechanic | Omp equivalent |
|---|---|
| `subagent_type: "poteto-agent"` | Omp workpool item or child worker under the assigning orchestrator |
| `Task` tool with `run_in_background` | Background bash job plus `wait`, or a workpool item; orchestrator joins at the gate |
| Per-role model slugs and `~/.cursor/rules/pstack-models.mdc` overrides | Orchestrator-assigned model or effort level on the Omp worker; no local model file |
| `/setup-pstack` role and budget setup | Orchestrator configuration; workers never run setup |
| `/deslop` and `cursor-team-kit` pre-commit gates (`control-ui`, `control-cli`, `no-comments`) | Main-agent verification at join; workers yield evidence and stop before verify |
| `todolist` tool for playbook steps | The workpool item order in the assignment; one `yield` per item |
| Opening a `poteto-agent` chat with an absolute skill path | Kickoff line pointing at `omp-plugin/skills/gsd-poteto/worker-omp.md` plus the goal and task |

## Autonomous workbook selection

Selection inside an autonomous run is by task shape, not by new user syntax. Signals fire in tier order; the first tier that fires wins (ONE workbook per step):

1. **T1 — explicit user/artifact ref:** a first-token/named entry, or the step artifact only one playbook consumes (existing capture → `trace-forensics`; prior trail → `session-pickup`; PR/stack → shipping/babysit). Beats scoring.
2. **T2 — suite entry workbook string:** the routed entry in the Suite selection table in `omp-plugin/skills/gsd-poteto/SKILL.md` (entry contracts in `command-suite.md`) names the playbook; every ENTRY playbook is also its tool's sole registry leg.
3. **T3 — registry verification leg:** the selected tool's `verification.playbooks[]` in `registry/tools.json` is its completion leg.
4. **T4 — prose only:** this shape table and the SKILL.md prose. Guidance for a human reader only: never overrides T1–T3, never a verdict leg, never auto-selected in code.

The suite → workbook → figure-it-out ladder is retained inside `workbook-select` as its internal fallback order: if no suite entry fits, match against the Task shape to playbook path table above; only when neither fits, route to the upstream `figure-it-out` skill.

The watch-vs-land precedence rule above governs any task that spans watching and landing; it is referenced here, not restated.

Trigger-shape guidance:

- Classify by the observable shape of the work (failing run, red PR checks, review findings, ambiguous spec, unverified build, interrupted session), not by the phrasing used to ask for it.
- Take the earliest precedence level that fits; do not force a workbook when a suite entry matches, and do not force either when neither fits.
- Lifecycle status, run, resume, audit, and help operations follow the lifecycle row of the suite table.

Principle-leaf selection by shape (path reference only):

| Task shape | Principle leaf |
|---|---|
| Verification against the real artifact | `prove-it-works` — `plugins/pstack/skills/principle-prove-it-works/SKILL.md` |
| Multi-step work sequenced as verifiable units | `sequence-verifiable-units` — `plugins/pstack/skills/principle-sequence-verifiable-units/SKILL.md` |
| Fan-out or context-heavy work | `guard-context-window` — `plugins/pstack/skills/principle-guard-the-context-window/SKILL.md` |

## Fan-out binding (v8)

A Swarm fan-out is bound mechanically by
`omp-plugin/scripts/fanout_dispatch.py`, not by prose. The chain:

1. **Assignment** — `{goal, units:[{id, task, tool?, verify?}]}`. `tool`
   is an optional explicit subcommand; otherwise the unit's task is
   scored by `runner.select_tool` (the selection contract above).
   `verify` is the ORCHESTRATOR-supplied verification predicate for the
   unit's task (a command join re-executes); it is trusted because the
   orchestrator authors the assignment.
2. **Binding** — each unit resolves to ONE subcommand and ONE workbook
   (the tool's single registry playbook leg under `playbooks/`, T3).
   Parked (no run record): material ambiguity, router fallback (no
   confident subcommand), a tool with no single steps-playbook leg, or
   a same-tool collision (the first unit wins the tool's active slot;
   `runner.py` also refuses against any live non-terminal run of that
   tool).
3. **Record + brief** — a bound unit is recorded via `runner.dispatch`
   (record-before-work), then its assignment brief (workbook steps
   verbatim + source attribution) and kickoff (exact line-1 contract)
   are written under `.gsd/fanout-dispatch/<fanout_id>/`.
4. **Join** — `fanout_dispatch.py join` validates each unit's verdict
   against the tool's declared legs BEFORE any transition, then VERIFIES
   the work by re-executing the unit's ORCHESTRATOR-supplied `verify`
   predicate (from the trusted manifest) to exit 0. Join NEVER executes
   the verdict author's command — the verdict author is the untrusted
   self-certifier, so executing its input would convert forgery into
   arbitrary shell execution in the orchestrator context. A unit without
   an orchestrator predicate, or whose predicate re-executes non-zero, is
   refused with the record untouched; the verdict's checks evidence is an
   attestation, not an execution source. A clean verdict drives selected
   → running → verifying → done, forward-only (a `verifying` run is never
   regressed). Join is idempotent: a run already `done` is reported done
   without re-executing its predicate; a run already `blocked`/`failed`
   is refused as terminal.
5. **Trace** — `dispatch_trace.py` (`json` | `html` | `tui`) is the
   read-only view of the chain: per fan-out it shows each unit's
   subcommand, workbook, run state, verdict, kickoff and brief checks,
   and asserts N bound units use N distinct subcommands and N distinct
   workbooks, each brief carrying only its own workbook. Exit 1 on any
   breach.
6. **Events** — `fanout_dispatch dispatch` and `join` append versioned
   envelope events (`run.started`, `unit.bound|parked|started|succeeded|failed`,
   `run.finished`) to `.gsd/_events/<fanout_id>.jsonl` via
   `dispatch_events.py`. Emission is best-effort and invisible: it never
   raises and never changes a return value or exit code. `dispatch_runtree.py`
   renders the log as a run → subagent → subcommand → workbook tree
   (`tui` | `html` | `json`, `--watch`, `--interactive`, `--no-color`).
   Order is by per-run `seq`, so late or duplicated lines cannot change a
   unit's final state.

7. **Near-miss first token** — `runner.near_miss()` flags a first token that is
   name-shaped (a separator-joined slug of two or more parts, or any slug after
   a leading `/`) and is a separator variant (`ci_ship`), a proper prefix of at
   least four characters (`ci-sh`), or a close typo (difflib ratio 0.8,
   `ci-ships`, `/refactr`) of a registered name. Routing is unchanged; the
   selection gains `warnings` and `near_miss`, and `runner.py dispatch` prints
   `WARNING:` on stderr. `--strict-first-token` raises a usage error (exit 2)
   before anything is recorded. Plain words and hyphenated English never
   qualify (the frozen selection corpus is the false-positive guard). The
   selection log keeps its fixed 15-key shape, so warnings are not persisted.

`plan` and `dispatch --dry-run` are pure (zero writes, byte-identical on
re-run). The tool binds and verifies; spawning stays with the
orchestrator (the Agent tool / `subagent_runner.py`). Five spawned
subagents use five different subcommands, each bound to its own
workbook.
