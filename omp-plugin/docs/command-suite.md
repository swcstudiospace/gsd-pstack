# Command suite (Omp)

Omp adaptations of Cursor-native loops and GSD commands. Upstream files are
read-only (submodules `gsd-core/`, `plugins/`); nothing here copies them.
Workers follow the Omp worker brief at
`omp-plugin/skills/gsd-poteto/worker-omp.md` for bar, operator rules, and PR
shape. That brief replaces upstream Cursor mechanics; see also
`docs/workbook-routing.md` for the Cursor-to-Omp mapping.

Conventions shared by all four entries below:

- **Iteration is worker-driven with a cap.** There is no stop-hook that
  re-feeds the prompt, no `Task run_in_background`, and no
  `subagent_type: "comment-sicko" / "poteto-agent" / "generalPurpose"`.
  The assigned Omp worker (or its workpool items / child workers under the
  assigning orchestrator) runs the loop explicitly and stops at the cap,
  then yields for HITL.
- **State lives under repo-local `.gsd/<entry>/`.** Never under
  `.cursor/ralph/`, never inside `gsd-core/` or `plugins/`.
- **`AskUserQuestion` / `vscode_askquestions` becomes HITL.** The worker
  yields `{ key, error }` or a blocker report to the orchestrator instead of
  prompting.
- **`gh` CLI stays the CI source of truth**, but `gh pr checks --watch`
  never runs unbounded: poll with `--json`, sleep between polls, cap the
  rounds, then HITL.

## Watch-vs-land precedence

When a task mixes watching CI/PR status with landing/merging, landing wins:
a task that includes landing/merging follows the shipping playbook via the
ci-ship entry; a watch-only task follows the babysit playbook. Stated once
here; referenced from the ralph-exec and ci-ship entries below.

## ralph-exec

Unattended single run to completion: execute every plan in one GSD phase.

- **Trigger task-shape:** phase execution request with a phase number and
  optional `--wave N` / `--gaps-only` / `--interactive`, plus an iteration
  budget (`max_iterations`, completion promise text or null).
- **Adapted coupling (upstream paths, Omp-adapted steps below):**
  - `plugins/ralph-loop/skills/ralph-loop/SKILL.md` (loop start, guardrails)
  - `plugins/ralph-loop/skills/cancel-ralph/SKILL.md` (stop condition)
  - `gsd-core/commands/gsd/execute-phase.md`, `requires: [phase, verify-work]`
- **Adaptations (upstream mandate -> Omp equivalent + why):**
  | Upstream mandate | Omp equivalent | Why |
  |---|---|---|
  | unlimited `max_iterations` | finite default cap | no re-feeding stop-hook in Omp; the worker stops at the cap, then HITL |
  | `generalPurpose` / Cursor `Task` agent types | workpool items / child workers, orchestrator-assigned effort | Cursor agent types do not exist in Omp |
  | `AskUserQuestion` | yield `{ key, error }` / blocker report to orchestrator | no interactive prompt primitive in unattended Omp workers |
- **Watch-vs-land rule (see above):** phase execution without landing stays here; a task that adds landing/merging routes to ci-ship and the shipping playbook.
- **Omp-adapted steps:**
  1. Parse `<arguments>` for phase number and literal flag tokens
     (`--wave`, `--gaps-only`, `--interactive`, `--force-mvp-gate`); absent
     flags are inactive.
  2. Write `.gsd/ralph-exec/scratchpad.md` with the `iteration:`,
     `max_iterations:`, `completion_promise:` frontmatter plus the task
     prompt (same schema as upstream, relocated path). Default
     `max_iterations` to a finite cap when the request passes 0/unlimited.
  3. Run the execute-phase flow end-to-end (dependency waves, subagent-per-plan
     via workpool items / child workers, checkpoints, verification) without
     spawning `general-purpose` Cursor agents; orchestrator assigns effort.
  4. After each wave/iteration, bump `iteration:` in the scratchpad and check
     the completion promise. Emit `<promise>TEXT</promise>` only when
     genuinely true, per upstream guardrails.
  5. Stop at promise-true or cap. Cancellation follows cancel-ralph adapted:
     read `iteration:` from `.gsd/ralph-exec/scratchpad.md`, remove
     `.gsd/ralph-exec/`, report `Cancelled ralph-exec (was at iteration N)`
     or `No active ralph-exec loop found`.
- **Done-checks:** scratchpad shows terminal iteration; no incomplete plans
  remain (or only the selected `--wave`/`--gaps-only` scope is done and the
  remainder is reported open); promise emitted only on genuine completion.
- **Isolation notes:** writes confined to the phase working tree plus
  `.gsd/ralph-exec/`; never writes `gsd-core/`, `plugins/`, or
  `.cursor/ralph/`. The stop-hook line `[Ralph loop iteration N.]` has no
  Omp equivalent and is dropped.

## ralph-debug

Failing behavior with a reproduction: bounded debug loop with adversarial
verification.

- **Trigger task-shape:** debug request with symptoms (and optional
  `--diagnose`, `list | status <slug> | continue <slug>`), plus an iteration
  budget.
- **Adapted coupling (upstream paths, Omp-adapted steps below):**
  - `plugins/ralph-loop/skills/ralph-loop/SKILL.md` (bounded iteration)
  - `plugins/ralph-loop/skills/cancel-ralph/SKILL.md` (stop condition)
  - `gsd-core/commands/gsd/debug.md` (no `requires` chain)
  - `plugins/pstack/skills/interrogate/SKILL.md` (prove findings with runs)
- **Adaptations (upstream mandate -> Omp equivalent + why):**
  | Upstream mandate | Omp equivalent | Why |
  |---|---|---|
  | unbounded loop | small finite cap (e.g. 5) regardless of upstream | no re-feeding stop-hook in Omp; the worker stops at the cap, then HITL |
  | `gsd-debugger` / `gsd-debug-session-manager` Cursor `Agent` types | workpool items / child workers | Cursor agent types do not exist in Omp |
  | `AskUserQuestion` on unclear intent | HITL yield | no interactive prompt primitive in unattended Omp workers |
- **Omp-adapted steps:**
  1. Parse subcommand/flag from `<arguments>` before the active-session check;
     list active sessions via `ls .gsd/ralph-debug/*.md` (relocated from
     `.planning/debug/*.md` listing in the upstream command).
  2. Write `.gsd/ralph-debug/scratchpad.md` (`iteration:`,
     `max_iterations:`, `completion_promise:` frontmatter plus symptoms).
     Cap the loop (default small, e.g. 5) regardless of upstream unlimited.
  3. Each iteration: one hypothesis, one run against the real code (repro
     script, failing test, command output). Keep the scientific-method
     checkpoint/continuation discipline; the `gsd-debugger` /
     `gsd-debug-session-manager` roles become workpool items / child workers,
     not Cursor `Agent` types.
  4. Adversarial pass per interrogate adapted: 2–4 child workers attempt to
     break the fix/design, each reporting title + exact command + printed
     output + intent-required output. `arena` Phases C/D/E are skipped as
     upstream directs; there is no `arena` import — rerun each claimed
     command to verify, keep only failures that break the stated intent,
     merge shared root causes. `disable-model-invocation: true` means the
     orchestrator dispatches adversaries; the worker never self-invokes.
     `in-your-own-words` intent restatement is a one-line intent quote, not a
     skill call; unclear intent goes to HITL rather than `AskUserQuestion`.
  5. `--diagnose` stops at the Root Cause Report with no fix applied. Stop at
     cap and yield blockers/suspects for HITL; cancel via the adapted
     cancel-ralph step (remove `.gsd/ralph-debug/`, report iteration).
- **Done-checks:** root cause evidenced by a run; fix (unless `--diagnose`)
  re-proves the failing run now passes; interrogate findings each carry
  command + output or the entry reports `no verified findings`.
- **Isolation notes:** repros stay in the worker's own tree / `.gsd/ralph-debug/`
  worktrees; never copies uncommitted scope into Cursor worktrees. No
  application-code edits from adversaries are applied — report only.

## ci-ship

Watch CI / PR status to green, then land the stack.

- **Trigger task-shape:** branch or PR whose checks must go green, then ship
  (phase number or milestone as the ship scope).
- **Adapted coupling (upstream paths, Omp-adapted steps below):**
  - `plugins/cursor-team-kit/skills/loop-on-ci/SKILL.md` (watch loop)
  - `plugins/cursor-team-kit/skills/fix-ci/SKILL.md` (one-failure-at-a-time fix)
  - `gsd-core/commands/gsd/ship.md`, `requires: [review, verify-work]`
- **Adaptations (upstream mandate -> Omp equivalent + why):**
  | Upstream mandate | Omp equivalent | Why |
  |---|---|---|
  | `gh pr checks --watch --fail-fast` unbounded | poll `gh pr checks --json` with sleep, capped rounds, then HITL | `gh --watch` never returns on its own; Omp caps the rounds, then HITL |
  | Cursor loop agents | Omp worker-driven fix rounds | Cursor agent types do not exist in Omp |
- **Watch-vs-land rule (see above):** landing/merging tasks land here via the shipping playbook; watch-only tasks stay with the babysit playbook.
- **Omp-adapted steps:**
  1. Confirm `review` and `verify-work` gates are already green; this entry
     does not waive them.
  2. Resolve the PR: `gh pr view --json number,url,headRefName`; inspect
     `gh pr checks --json name,bucket,state,workflow,link` before any wait.
  3. Already-failed checks go to the fix-ci path first; pending checks are
     polled (`gh pr checks` re-run per round with sleep), not
     `gh pr checks --watch --fail-fast` unbounded. Cap the rounds; then HITL.
  4. Per failure round: extract the first actionable error (`gh run view
     <run-id> --log-failed` for GHA links, otherwise the check `link`
     target), apply the smallest safe fix, push, re-run the full
     `gh pr checks --json ...` set (the set can change after each push).
     One failure cause per fix; never `--no-verify`; flake gets one retry
     with evidence, then is reported.
  5. Failure clearly unrelated to the PR and fixed on main: merge latest main
     instead of widening the PR. When green, run the ship flow (push branch,
     create review-ready PR per the worker brief, track merge).
- **Done-checks:** `gh pr checks` shows the full attached set green; failure
  summary + fixes in iteration order reported; PR URL recorded.
- **Isolation notes:** each fix stays scoped to its failure; no unrelated
  refactors ride along. State (last check set, round count) under
  `.gsd/ci-ship/`; no submodule writes.

## review-fix

Review the change, stress it adversarially, clear comment debt, fix, and
re-verify — bounded, then HITL.

- **Trigger task-shape:** phase review request (`<phase-number>`
  `[--depth=quick|standard|deep] [--files ...] [--fix [--all] [--auto]]`),
  optionally with `reviewer-lane` flags, plus adversarial / comment-hygiene
  scope.
- **Adapted coupling (upstream paths, Omp-adapted steps below):**
  - `gsd-core/commands/gsd/code-review.md`,
    `requires: [config, import, phase, quick, review]`
  - `plugins/pstack/skills/interrogate/SKILL.md` (run-proven findings only)
  - `plugins/pstack/skills/no-comments/SKILL.md` (comment-debt pass)
  - `plugins/cursor-team-kit/skills/fix-ci/SKILL.md` (apply smallest fix,
    re-check until green)
- **Adaptations (upstream mandate -> Omp equivalent + why):**
  | Upstream mandate | Omp equivalent | Why |
  |---|---|---|
  | `Task subagent_type: "comment-sicko"` fresh-eyes reviewer | one child worker as fresh-eyes reviewer, orchestrator-set reasoning | Cursor `Task` subagent types do not exist in Omp |
  | poteto-mode reasoning level | orchestrator-assigned reasoning | no local model file in Omp |
  | interactive wait for encoding approval | delete, report open, sketch out-of-scope work | unattended runs need caller pre-approval; no `AskUserQuestion` in workers |
- **Omp-adapted steps:**
  1. Parse phase number, `--depth`, `--files` (highest scoping precedence:
     `--files` > `SUMMARY.md` > git diff fallback), `--fix/--all/--auto`,
     and any `review-lane` flags. Enforce upstream gates: phase validation,
     `workflow.code_review` config gate, empty-scope skip. Reviewer lanes run
     via `gsd_run review-lane dispatch-step ...` shell form with
     space-separated flags, explicit slugs, stdin paths, and a fresh
     `--run-dir`; lane output is corroborating evidence only — one
     `{phase}-REVIEW.md` schema, written after verifying each claim against
     source. Severity-classify findings (Critical/Warning/Info).
  2. Interrogate pass (adapted as in ralph-debug): adversaries break the
     change, every surviving finding carries its proving command + output;
     unverified style/naming/structure/risk claims are dropped.
  3. Comment-debt pass per no-comments adapted: scope defaults to the
     caller's files/diff, else branch diff vs base through the working tree.
     One child worker acts as the fresh-eyes reviewer (replaces
     `Task subagent_type: "comment-sicko"`); reasoning level comes from the
     orchestrator, not poteto-mode. Apply the accept/reject rules upstream
     (reject app-code edits, scope escapes, exception-protected deletions,
     misstated kills; kills need proof, thin keeps get symbol-traced or
     `/why`-probed by direct lookup). Trivial accepted flags get direct
     fixes; shaped fixes get one sketch pass, then implementation of the
     smallest root-cause fix in scope — never symptom guards, never
     out-of-fence widening. Constraint comments (`do not remove`, `talk to X`)
     become encoding offers: unattended runs need caller pre-approval, so
     without it delete, report open, and sketch out-of-scope work; no
     interactive wait inside the worker.
  4. Fix loop per `--fix`: default scope Critical + Warning (`--all` adds
     Info); `--auto` re-review iterates capped at 3, then HITL. Each round
     applies the fix-ci discipline (first actionable error, smallest safe
     fix, re-check).
- **Done-checks:** `{phase}-REVIEW.md` written with severity findings;
  every kept finding is run-proven; deletion/encoding/open-work counts
  reported; `--auto` loop terminated at cap or green with the next action
  stated.
- **Isolation notes:** review writes only `{phase}-REVIEW.md` plus in-scope
  fixes and `.gsd/review-fix/` state; never edits review-lane prompts,
  upstream skills, or out-of-scope files to satisfy a finding.

## Root lifecycle mapping

Agent-invoked lifecycle ops map to existing commands. These are
worker-selected like workbooks with no new user syntax per the settled
routing decision.

| Lifecycle op | Existing command(s) |
| --- | --- |
| status | gsd-progress / gsd-stats |
| run | gsd-autonomous |
| resume | gsd-resume-work |
| audit | gsd-audit-milestone |
| help | gsd-help |

## ralph-exec hardening

Hardening rules for the ralph-exec loop above:

- **Loop invariant:** frozen plan hash per Sub-Issue.
- **Iteration cap:** max 5 iterations, then HITL escape.
- **Stall detection:** no new failing-check delta for 2 consecutive
  iterations -> Blocked + HITL with logs.
- **State carryover:** patch + failing logs only.
- **Per-iteration log artifact** linked to the parent Linear Sub-Issue.
- **Resume key:** plan-hash + iteration count; reruns skip completed
  iterations.
- **Plan edits inside the loop forbidden:** scope changes route to HITL.
