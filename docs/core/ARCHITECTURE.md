# Core architecture

How the single `/gsd-poteto` entry point layers over the retained
GSD-Core commands, the plugin collection, and the Omp adaptations in
this repo. Paths are repo-relative and references only — nothing here
copies upstream content. Every cited path is marked `verified`
(present on disk when this file was written) or `unverified`
(agreed to land in the same change; not yet on disk).

Grounding docs, all `verified`:

- `omp-plugin/docs/command-suite.md` — suite entry contracts
- `docs/suite/AUDIT.md` — keep / merge / rename / deprecate dispositions
- `docs/degraded-modes.md` — degraded-mode matrix, HITL, merge gating
- `omp-plugin/skills/gsd-poteto/SKILL.md` — root command, selection table
- `omp-plugin/skills/gsd-poteto/worker-omp.md` — Omp worker brief
- `omp-plugin/docs/workbook-routing.md` — task-shape to workbook routing
- `omp-plugin/docs/verification-protocol.md` — prove-it-works protocol
- `docs/core/WORKFLOW-STACKS.md` — cross GSD-Core/Cursor workflow stacks and circuit breaker
- `docs/synthesis.md` — what was built, deviations, residual risk

## 1. Layering (plain text)

```text
L0  ROOT COMMAND — one user syntax, unchanged
    /gsd-poteto [free text] [--from N] [--to N] [--only N]
                [--interactive] [--converge|--cross-ai]
      skill: omp-plugin/skills/gsd-poteto/SKILL.md        [verified]

L1  SELECTION — agent-autonomous, no new user syntax
    task shape -> suite_route -> one suite entry (or a workbook)
      today: selection table in SKILL.md § Suite selection [verified]
      tool : omp-plugin/scripts/suite_route.py             [verified]

L2  COUPLED ENTRIES + LIFECYCLE
    21 coupled entries (all verified headings in command-suite.md,
    incl. ralph-milestone) + 5 lifecycle ops = 26 routable
      contracts: omp-plugin/docs/command-suite.md          [verified]
      audit    : docs/suite/AUDIT.md                       [verified]
    lifecycle: status/run/resume/audit/help ->
      gsd-progress / gsd-stats / gsd-autonomous /
      gsd-resume-work / gsd-audit-milestone / gsd-help     [verified]

L3  WORKBOOKS + PRINCIPLES (pstack, read-only upstream)
    playbooks : plugins/pstack/skills/poteto-mode/playbooks/*.md
                                                             [verified]
    workbooks : plugins/pstack/skills/interrogate/SKILL.md [verified]
                plugins/pstack/skills/no-comments/SKILL.md [verified]
                plugins/pstack/skills/architect/SKILL.md   [verified]
                plugins/pstack/skills/swarm/SKILL.md       [verified]
    principles: plugins/pstack/skills/principle-prove-it-works/SKILL.md
                                                             [verified]
                plugins/pstack/skills/principle-sequence-verifiable-units/SKILL.md
                                                             [verified]
    routing   : omp-plugin/docs/workbook-routing.md        [verified]

L4  CORE TOOLS (this repo, stdlib only)
    omp-plugin/scripts/suite_route.py    selection         [verified]
    omp-plugin/scripts/memory_bridge.py  memory merge      [verified]
    omp-plugin/scripts/ralph_milestone.py ralph+milestone  [verified]
    omp-plugin/scripts/workflow_stack.py workflow stacks    [verified]
    omp-plugin/scripts/workpool_plan.py  pool planner      [verified]
    omp-plugin/scripts/memory_fabric.py  memory fabric     [verified]
    omp-plugin/scripts/session_steer.py  session steering  [verified]
    omp-plugin/scripts/validate-plugins.sh  path validator [verified]
    omp-plugin/scripts/install.sh           skill installer [verified]

L5  VERIFICATION — prove it works, per unit, then join
    omp-plugin/docs/verification-protocol.md               [verified]
    docs/degraded-modes.md (HITL / merge gating)           [verified]
    worker brief: omp-plugin/skills/gsd-poteto/worker-omp.md
                                                             [verified]
```

Precedence inside a run (from `workbook-routing.md` § Autonomous
workbook selection): suite entry by task shape first, workbook
playbook second, `figure-it-out` last resort. Watch-vs-land: a task
that includes landing/merging goes to ci-ship / shipping; watch-only
goes to babysit. Selection changes no user syntax.

## 2. Coupled entries (21) + lifecycle

The 21 suite entries below are verified headings in
`omp-plugin/docs/command-suite.md` (including `## ralph-milestone`,
currently near line 759) and rows in `docs/suite/AUDIT.md`
§ Suite expansion. `ralph-milestone` is mechanised by
`omp-plugin/scripts/ralph_milestone.py` over already-verified
ralph-loop and milestone-lifecycle paths — it is a verified suite
heading like the rest, not a coupled-via-tool-only entry. Counts are
drift-guarded by `omp-plugin/scripts/catalog_lint.py` (command-suite
headings = SKILL.md selection table = `suite_route.py` entry keys);
trust its output over any prose count. Lifecycle ops are existing
commands, not new entries (`command-suite.md` § Root lifecycle
mapping): 21 coupled + 5 lifecycle = 26 routable ops.

| # | Entry | GSD command (verified) | Plugin skill / workbook (verified) |
|---|---|---|---|
| 1 | ralph-exec | `gsd-core/commands/gsd/execute-phase.md` | `plugins/ralph-loop/skills/ralph-loop/SKILL.md` |
| 2 | ralph-debug | `gsd-core/commands/gsd/debug.md` | `plugins/ralph-loop/skills/ralph-loop/SKILL.md`; `plugins/pstack/skills/interrogate/SKILL.md` |
| 3 | ci-ship | `gsd-core/commands/gsd/ship.md` | `plugins/cursor-team-kit/skills/loop-on-ci/SKILL.md`; `plugins/cursor-team-kit/skills/fix-ci/SKILL.md` |
| 4 | review-fix | `gsd-core/commands/gsd/code-review.md` | `plugins/pstack/skills/interrogate/SKILL.md`; `plugins/pstack/skills/no-comments/SKILL.md` |
| 5 | plan-forge | `gsd-core/commands/gsd/plan-phase.md` | `plugins/pstack/skills/architect/SKILL.md` |
| 6 | spec-sharpen | `gsd-core/commands/gsd/spec-phase.md` | `plugins/pstack/skills/sharpen/SKILL.md` |
| 7 | execute-wave | `gsd-core/commands/gsd/execute-phase.md` | `plugins/pstack/skills/swarm/SKILL.md` |
| 8 | verify-uat | `gsd-core/commands/gsd/verify-work.md` | `plugins/cursor-team-kit/skills/verify-this/SKILL.md` |
| 9 | audit-sweep | `gsd-core/commands/gsd/audit-milestone.md`; `gsd-core/commands/gsd/audit-uat.md` | `plugins/pstack/skills/blast-radius/SKILL.md`; `plugins/pstack/skills/show-me-your-work/SKILL.md` |
| 10 | secure-gate | `gsd-core/commands/gsd/secure-phase.md` | `plugins/thermos/skills/thermo-nuclear-review/SKILL.md` |
| 11 | docs-verify | `gsd-core/commands/gsd/docs-update.md` | `plugins/pstack/skills/technical-writing/SKILL.md` |
| 12 | ui-contract | `gsd-core/commands/gsd/ui-phase.md` | `plugins/cursor-team-kit/skills/control-ui/SKILL.md` |
| 13 | spike-prototype | `gsd-core/commands/gsd/spike.md` | `plugins/pstack/skills/poteto-mode/playbooks/prototype.md` |
| 14 | quick-fanout | `gsd-core/commands/gsd/quick-batch.md` | `plugins/pstack/skills/swarm/SKILL.md` |
| 15 | learn-close | `gsd-core/commands/gsd/extract-learnings.md` | `plugins/pstack/skills/reflect/SKILL.md` |
| 16 | resume-pickup | `gsd-core/commands/gsd/resume-work.md` | `plugins/pstack/skills/recall/SKILL.md` |
| 17 | ralph-milestone | `gsd-core/commands/gsd/autonomous.md`; `gsd-core/commands/gsd/audit-milestone.md`; `gsd-core/commands/gsd/complete-milestone.md` (all verified) | `plugins/ralph-loop/skills/ralph-loop/SKILL.md` (verified); tool `omp-plugin/scripts/ralph_milestone.py` (verified) |
| 18 | ui-review-loop | `gsd-core/commands/gsd/ui-review.md` | `plugins/cursor-team-kit/skills/control-ui/SKILL.md` |
| 19 | code-review-deep | `gsd-core/commands/gsd/code-review.md` | `plugins/thermos/skills/thermo-nuclear-code-quality-review/SKILL.md` |
| 20 | phase-undo | `gsd-core/commands/gsd/undo.md` | `plugins/pstack/skills/poteto-mode/playbooks/pause-safely.md` |
| 21 | eval-audit | `gsd-core/commands/gsd/eval-review.md` | `plugins/pstack/skills/create-verification-skill/SKILL.md` |

Lifecycle (not new entries, all verified):
`gsd-core/commands/gsd/progress.md`,
`gsd-core/commands/gsd/stats.md`,
`gsd-core/commands/gsd/autonomous.md`,
`gsd-core/commands/gsd/resume-work.md`,
`gsd-core/commands/gsd/audit-milestone.md`,
`gsd-core/commands/gsd/help.md`.

## 3. State homes: suite scratch vs planning state

| Home | Owns | Status |
|---|---|---|
| `.gsd/` + entry name, e.g. `.gsd/ralph-exec/scratchpad.md` | Suite-entry scratch state: iteration, cap, completion promise, sketches, ballots, round counts | created at runtime by the entry; absent until first run (`unverified` as a tree) |
| `.planning/` | GSD planning state: `STATE.md`, `ROADMAP.md`, phase artifacts (CONTEXT, PLAN, SUMMARY) | verified tree in this repo |

Rule: suite scratch lives under the entry dir, never under `.cursor/ralph/`,
never inside `gsd-core/` or `plugins/`, and never masquerades as planning
state. Planning files are updated by the underlying GSD command, not by
suite scratch. Evidence pointers may live in `.planning/` or Omp scratch
space; the yield carries only the pointer (`verification-protocol.md`).

## 4. Upstream read-only rule

`gsd-core/` and `plugins/` are submodules (`.gitmodules`, verified) and
are read-only from this repo: suite entries reference upstream commands
and skills by path, adapt their steps in `omp-plugin/docs/command-suite.md`,
and never edit, copy, or merge upstream files locally. A needed upstream
change is an upstream decision (see the thermo mirror disposition in
`docs/suite/AUDIT.md`). Local code lives in `omp-plugin/` and `docs/`.
The bash validator enforces the boundary fail-closed:
`omp-plugin/scripts/validate-plugins.sh` (verified) checks every path in
`omp-plugin/required-plugins.txt` (verified) resolves.

## 5. No-new-subagents policy

This layer adds zero subagents. Work is executed by:

- Existing GSD-Core agents under `gsd-core/agents/` (verified directory;
  e.g. `gsd-core/agents/gsd-executor.md`, `gsd-core/agents/gsd-planner.md`,
  `gsd-core/agents/gsd-verifier.md`, all verified), invoked through the
  Omp equivalents (workpool items / child workers) per
  `omp-plugin/docs/workbook-routing.md`, not Cursor agent types.
- The external Swarm roster A01–A30, deployed by task shape, not by new
  agents: A01 orchestrates; specialists are picked by capability for the
  shape at hand. Roster home is the sibling `agent-swarm` checkout
  (`omp/agents/a01-orchestrator.md` … `a30-custody-compliance.md`);
  verified present in that sibling checkout at writing time, external to
  this repo, so marked `verified-external`.

Worker rules for every dispatched unit are the Omp worker brief
(`omp-plugin/skills/gsd-poteto/worker-omp.md`, verified): read the brief
first, the kickoff bar is the whole bar, HITL only for deploys, deleted
data, force-push to a shared branch, outside messages, a failing run at
this head, or a user-hit bug.

## 6. Verification layer (prove it works)

Every unit ends in a check against the real artifact
(`omp-plugin/docs/verification-protocol.md`, verified): run the changed
behavior, read the produced value, or inspect the diff — never a compile,
a timestamp, or a self-report. One change per unit, then its check, before
the next unit; a red unit is fixed at the point of failure, never folded
into a later unit. Short proof travels inline in the yield; long proof
lives in a file or PR comment with only the pointer inline.

Degraded modes (`docs/degraded-modes.md`, verified): tracking offline
queues sync debt and keeps `pass` verdicts; review/CI unavailable blocks
merge only; poteto-mode unavailable fails verification explicitly (no
silent pass); reduced Swarm capacity lowers concurrency and continues
independent lines. Retry-then-decide: one bounded retry with failure
evidence, then HITL grey-area acceptance, both verdicts recorded.

## 7. Path verification ledger

| Path | Status |
|---|---|
| `omp-plugin/docs/command-suite.md`, `docs/suite/AUDIT.md`, `docs/degraded-modes.md` | verified |
| `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/skills/gsd-poteto/worker-omp.md` | verified |
| `omp-plugin/docs/workbook-routing.md`, `omp-plugin/docs/verification-protocol.md`, `docs/synthesis.md` | verified |
| `omp-plugin/scripts/validate-plugins.sh`, `omp-plugin/scripts/install.sh`, `omp-plugin/required-plugins.txt`, `.gitmodules` | verified |
| `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/memory_bridge.py`, `omp-plugin/scripts/ralph_milestone.py` | verified (landed in same change) |
| `omp-plugin/scripts/catalog_lint.py` | verified (drift guard for the 21 + 5 counts above) |
| All `gsd-core/commands/gsd/*.md` and `plugins/*/skills/**/SKILL.md` rows in §2 | verified (each path checked on disk) |
| `.planning/` tree | verified |
| `.gsd/` entry trees | unverified — created at runtime by an entry |
| Swarm A01–A30 under sibling `agent-swarm/omp/agents/` | verified-external |
## 8. Governed cue namespace (SPE-48092)

Tool cues in `omp-plugin/registry/tools.json` are `[pattern, weight, family]`
triples allocated from the registry's root `cue_namespace` (version,
`governed_by`, and a `families` map). `tool_registry.validate_registry`
enforces it whenever any tool declares cues: the namespace must be present and
well-formed (kebab-case families, non-empty descriptions up to 200 chars,
unique integer weights 2..5), every cue family must be in the namespace, its
weight must be allowed by that family, patterns are unique across tools (one
pattern, one owner) and every declared family must be allocated to at least
one cue. `runner.score_tool` labels matched cues `cue:<family>:<pattern>` and
every dispatch outcome (explicit, explicit first token, autonomous, fallback,
ambiguity park, programme-shape park) writes a selection-log line with mode,
tool, score, cues_matched, rivals and rationale.

## 9. Code quality gate (v14 phase 60)

`omp-plugin/scripts/code_quality.py` is a deterministic, stdlib-only pattern
gate over `core_app` and `omp-plugin/scripts` (`*.py`, `*.js`, `*.html`).
Python AST rules: `bare-except`, `swallowed-exception` (except
Exception/BaseException, incl. tuple forms, whose body is only pass/continue/
Ellipsis), `mutable-default` (list/dict/set literals, comprehensions or
list()/dict()/set() calls), `eval-exec`, `shell-true`,
`open-without-encoding` (text mode without a non-None `encoding=` positional
or keyword), `path-text-without-encoding` (`Path.read_text`/`write_text`
without encoding), `assert-in-product`, `unsafe-deserialization`
(`pickle.load`/`pickle.loads`/`_pickle.load`/`_pickle.loads`/
`marshal.load`/`marshal.loads`, resolved only through imports and
assignment aliases visible at the call site — including conditional
expressions and container subscripts, with defaults resolved at
definition time against call-time outer scopes — unimported
duck-typed roots are not flagged; star imports use hardcoded
`__all__` tables and never import scanned code), `unsafe-yaml-load`
(`yaml.unsafe_load` or `yaml.load` without a safe `Loader`) and
`insecure-tempfile` (`tempfile.mktemp`). Web rules: `dom-html-sink`
(innerHTML/outerHTML `=`/`+=`, insertAdjacentHTML, document.write) and
`js-eval`. An inline marker `# code-quality: allow[<rule>]` (Python comments,
tokenized so string literals are ignored) or `// code-quality: allow[<rule>]` /
`/* code-quality: allow[<rule>] */` (JS/HTML comments, quoted strings ignored)
on the offending node's first line or the line before suppresses only the
named rule(s); there is no path allowlist. Exit 0 clean, 1 violations, 2
usage/io errors. `--self-test` seeds each rule in a temp directory; CI Core
tools guard compiles, self-tests and runs the gate.
