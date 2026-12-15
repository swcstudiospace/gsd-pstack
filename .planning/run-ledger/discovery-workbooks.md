# Discovery: workbook catalog — 22 pstack playbooks + omp-plugin workbook docs

Wave-1 discovery (A03 ARCH). Repo `/root/src/repos/gsd-pstack` @ `8cfa5c1`.
`plugins/` is READ-ONLY upstream; nothing here edits it. All purpose text is
the playbook's own head line; all outputs are the playbook's stated
`**Reply:**` line (or terminal step where no Reply line exists).

## Sources and abbreviations

| Short name | File | Role |
|---|---|---|
| UP-SKILL | `plugins/pstack/skills/poteto-mode/SKILL.md` | Upstream matcher. `## Playbooks` at :106-110 lists all 22 titles in prose (line 110). |
| WR | `omp-plugin/docs/workbook-routing.md` | Omp shape→path table. All 22 rows at :12-33; watch-vs-land at :35; autonomous precedence (suite → workbook → figure-it-out) at :53-57. |
| SKILL | `omp-plugin/skills/gsd-poteto/SKILL.md` | Omp adaptation. Workbook-selection bullets :62-69 (prose route for investigation/bug fix/perf/refactor/prototype at :69); Suite selection table :83-112. |
| CS | `omp-plugin/docs/command-suite.md` | Entry contracts. Watch-vs-land precedence :27-33; headings per entry (ci-ship :128, spike-prototype :647, phase-undo :982, eval-audit :1028, resume-pickup :773). |
| ROUTER | `omp-plugin/scripts/suite_route.py` (TS twin `suite_route.ts`) | Deterministic shape scorer. Entry table :50+ mirrors SKILL suite table; `workbook` string per entry; `PRIORITY` tie-break near :410-433. |
| REG | `omp-plugin/registry/tools.json` | 62-tool registry. `verification.playbooks[]` are declared verification legs (consumed at `omp-plugin/scripts/runner.py:338`; `omp-plugin/scripts/workbook_verifier.py:11-16`). |
| PB | `plugins/pstack/skills/poteto-mode/playbooks/<id>.md` | The playbook itself. Stable id = filename stem. |

## Reachability verdicts — definitions used

One primary verdict per playbook, strongest mechanism first:

- **wired** — the deterministic router names it: ROUTER entry `workbook`
  string contains the playbook (path or named playbook) AND that entry has
  scoring patterns + priority. Shape→playbook is machine-selected.
- **leg** — not named in any ROUTER workbook string, but declared as a
  registry verification leg (`verification.playbooks[]`) of a covered tool.
  The router selects the tool; the playbook is the completion-evidence leg.
- **prose** — named only in prose couplings: CS adapted-coupling bullets,
  SKILL workbook-selection prose, or cross-playbook invocation. No router
  string, no registry leg.
- **unreachable** — router-unreachable: no suite entry, no registry leg, no
  CS/SKILL prose coupling in `omp-plugin`. Reachable only through the WR
  fallback table (WR:12-33, ROUTER fallback entry workbook string
  `workbook-routing.md Autonomous workbook selection…`) and UP-SKILL:110.
  Strictly, the unreachable set is empty — WR prose reaches all 22; the
  verdict records that no deterministic Omp mechanism reaches them.

## Flagged evidence (read first)

### F-1 `feature.md` lifecycle misassignment

- REG `lifecycle` entry: `entry_point` = `command-suite.md#root-lifecycle-mapping`
  (REG:213), workflow “discuss/plan/execute/verify/ship via the matching GSD
  workflow”, `verification.playbooks[] = [feature.md]` (REG:228).
- CS Root lifecycle mapping (CS:236-248) maps lifecycle ops to
  `gsd-progress / gsd-stats` (status), `gsd-autonomous` (run),
  `gsd-resume-work` (resume), `gsd-audit-milestone` (audit), `gsd-help`
  (help). No op is Feature; none of these commands is the Feature playbook.
- PB `feature.md:3` is a build playbook (“You own the design… Delegate
  implementation”), step 8 “Run **Opening a PR**” (:17), Reply “what you
  built…” (:21). It produces no lifecycle artefact.
- The same playbook is simultaneously the leg for `execute-wave`
  (REG:98, workflow `gsd-execute-phase wave execution`). One playbook leg
  therefore cannot distinguish execute-wave completion from lifecycle
  completion. **Verdict stays `leg`, misassigned for `lifecycle`.**

### F-2 `babysit.md` indistinguishability

- There is no babysit router entry. ROUTER has only `ci-ship`
  (ROUTER:85-102; PRIORITY places `ci-ship` second, priority comment
  ROUTER:410-413). SKILL suite table has only “PR checks red inside ship
  flow → ci-ship” (SKILL:92).
- REG `ci-ship` carries **both** legs in one tool:
  `verification.playbooks[] = [shipping.md, babysit.md]` (REG:125-126) —
  shipping first.
- Watch-vs-land is decided by prose only: CS:27-33 (“landing/merging →
  shipping playbook via ci-ship; watch-only → babysit playbook”), restated
  CS:143, WR:35. Grep of ROUTER/SKILL/CS for `babysit` finds no scoring
  pattern for it (only REG:126, CS:31, CS:143).
- The mode distinction lives inside the playbook, invisible to the router:
  PB `babysit.md:3-6` — declare `drive` / `threads-only` / `check` in the
  first line before any poll. A one-pass `check` and a loops-to-merge-ready
  `drive` score the identical `ci-ship` entry; only landing verbs flip the
  outcome (to shipping, which merges — the opposite of watch-only intent).
- Name collision compounds it: UP-SKILL Non-negotiables route “PR status →
  the **Babysit** playbook, not Cursor's built-in babysit skill”
  (UP-SKILL:27); `plugins/pstack/README.md:267` records the same split.
  PB `opening-a-pr.md:9`: “Opening a PR does not start a babysit” — the
  babysit trigger itself is prose-only.

### F-3 `session-pickup.md` registry denial (found while cataloguing)

- ROUTER `resume-pickup` workbook string names it:
  `command-suite.md#resume-pickup (gsd-resume-work) / playbooks/session-pickup.md`
  (ROUTER:280; TS twin :257).
- REG `resume-pickup` verification has `playbooks: []` and
  `ww_note: "no resume playbook exists; covered by the named WW task until one does"`
  (REG:379-383) — contradicted by the file on disk and by ROUTER:280.
  Primary verdict below is `wired` on the router evidence; the registry
  leg is absent and its note is stale.

## The 22-playbook catalog

Purpose = PB head line (usually :3). Inputs = trigger/required inputs as
stated in WR row + PB steps. Outputs = PB `**Reply:**` line or terminal step.
WR row = shape text at `workbook-routing.md:<line>`; every playbook also
appears in the UP-SKILL:110 prose list (not repeated per row).

| # | Stable id | Purpose (PB head) | Applicability signals (WR / SKILL / CS / ROUTER / REG) | Inputs (as stated) | Outputs (as stated) | Verdict |
|---|---|---|---|---|---|---|
| 1 | `authoring-a-skill` | “You own the skill's voice” — author/modify a skill (PB:3) | WR:23 “Drafting a new reusable skill”. No SKILL/CS/ROUTER/REG coupling (grep: only WR). Terminal step invokes Opening a PR (PB:8) | A skill to author or modify; Cursor built-in `create-skill` (PB:5) | Reply (PB:12): summary of the skill, key design decisions, validation notes; PR opened | **unreachable** (WR-prose only) |
| 2 | `autonomous-run` | “You own the exit condition… drive to it without stopping” (PB:3) | WR:32 “Unattended single run to completion”. SKILL suite neighbour `ralph-exec` (SKILL:89). ROUTER `ralph-exec` workbook = CS only (ROUTER:61). REG leg of `ralph-exec` (REG:49) | Checkable exit predicate stated before iteration 1 (PB:5); wake event or heartbeat interval (PB:6) | Reply (PB:13): exit condition, iterations, landed/discarded, final predicate state | **leg** (ralph-exec) |
| 3 | `autopilot-full` | “You own the verdicts, never the PRs… nothing merges until your swarm… has proven the code” (PB:3) | WR:33 “Unattended full-stack run”. Cross-refs only: own PB:5 → shipping patch-id rule; PB:8 → `opening-a-pr.md`, `babysit.md`. No SKILL/CS/ROUTER/REG hit | PR queue + operator gates/grants (PB:7 step 1); forge resolved once (PB:8) | Reply (PB:25): per-PR state/verdict, merged, countersigns, open operator gates, parked follow-ups, PR links + trails | **unreachable** (WR-prose only) |
| 4 | `autopilot-stack` | “Run the Autopilot-full playbook, but do not merge” (PB:3) | WR:34 “Unattended stacked change run”. PB:6 cites `opening-a-pr.md`. No other coupling | Autopilot-full queue with stack relations (PB:6); no-merge rule restated every loop tick (PB:5) | Reply (PB:8): each PR with its verdict, in place of what merged | **unreachable** (WR-prose only) |
| 5 | `babysit` | “You own the merge frontier… stop where the human's call begins” (PB:3) | WR:25 “Watching CI or PR status to green”. CS prose only (CS:31, CS:143). REG second leg of `ci-ship` (REG:126). No ROUTER entry/pattern | One PR/stack; mode declared first (`drive`/`threads-only`/`check`, PB:5); forge `gh` or `origin pr` (PB:6) | No `**Reply:**` line; terminal rule PB:10: “Owner approval is a wait. Babysitting never authorizes merging.” Status/merge-ready report is the output (PB:5) | **leg** (ci-ship, 2nd leg) — see F-2 |
| 6 | `bug-fix` | “You own this task… Every shipped line traces to runtime evidence” (PB:3-5) | WR:14 “Failing behavior with a reproduction”. SKILL prose route (SKILL:69). REG leg of `ralph-debug` (REG:203); CS entry is `command-suite.md#ralph-debug` (REG:188) | Defect + matching control surface to reproduce on (PB:9 step 1) | Reply (PB:15): broken/root cause/fix/verification + failing-then-passing repro verbatim; PR via Opening a PR (PB:13) | **leg** (ralph-debug) |
| 7 | `eval` | “You own the experiment design. Plan, blind, run, synthesize” (PB:3) | WR:24 “Designing or running a scored evaluation”. ROUTER `eval-audit` is a different job (retroactive coverage audit, ROUTER:335-348; CS:1028) — no coupling to this PB found. No REG leg | Preregistered variants/tasks/checks/thresholds frozen before running (PB:17 step 1); sanitized candidate environments (PB:18) | Reply (PB:25): variant, checks/rubric, per-candidate notes, judge verdict, blinded pairs, synthesis, promote/trim/reject | **unreachable** (WR-prose only; ≠ eval-audit) |
| 8 | `feature` | “You own the design. Plan, review, verify” (PB:3) | WR:12 “New user-visible behavior or vertical slice”. REG leg of `execute-wave` (REG:98) **and** `lifecycle` (REG:228) — see F-1. No ROUTER/CS coupling | Affected subsystem to trace (PB:7); `architect` shape (PB:8) | Reply (PB:21): built, choices+why, throughput checkpoint, open decisions; Opening a PR (PB:17) | **leg** (execute-wave; misassigned to lifecycle) |
| 9 | `hillclimb` | “You own the metric and the experiment's integrity… one change, one measurement, keep or revert” (PB:3) | WR:16 “Open-ended search over an objective”. Cross-PB only: `perf-issue.md:23` routes sustained work here; borrows `autonomous-run.md` wake mechanism (PB:16). No omp SKILL/CS/ROUTER/REG coupling | One metric + direction + stop predicate pairing target with attempt floor (PB:7); frozen harness (PB:8) | Reply (PB:21): metric/target, baseline→final delta, kept vs reverted, `decision.tsv` path; Opening a PR stacked (PB:19) | **unreachable** (WR-prose only) |
| 10 | `investigation` | “You own the answer… read-only… cited explanation or recommendation, not a code change” (PB:3-5) | WR:17 “Open question about how the system behaves”. SKILL prose route (SKILL:69) | The question; code trace + `why` skill for motivation questions (PB:7) | Reply (PB:14): investigation output (Overview/Key Concepts/How It Works/Where Things Live/Gotchas) or tradeoffs table | **prose** (SKILL:69) |
| 11 | `multi-phase-plan` | “You own the plan, not the code… Do not implement” (PB:3) | WR:22 “Multi-step effort needing a staged plan first”. REG leg of `plan-forge` (REG:253); PB:6 delegates open questions to `prototype.md` | A multi-PR change (skip if 1–2 files, PB:5); PR ids in landing order + dependency graph (PB:8) | Reply (PB:11): plan path, PR ids+dependencies, review-gated set, what stays unproven; execution waits for operator go (PB:10) | **leg** (plan-forge) |
| 12 | `opening-a-pr` | “Invoked at the end of every other playbook” (PB:3); title PB:1 | WR:27 “Opening a pull request”. Cross-PB invocation prose: `feature.md:17`, `bug-fix.md:13`, `perf-issue.md:21`, `refactoring.md:14`, `hillclimb.md:19`, `authoring-a-skill.md:8`, `visual-parity.md:9`, `autopilot-full.md:8`, `autopilot-stack.md:6`. No ROUTER/REG leg | Git worktree off trunk; small landable commits (PB:5) | Ready PR (`draft: false`) with ≤40-line body under `## Why/What changed/Scope/Tradeoffs/Blast Radius/Verification` (PB:7-9). No `**Reply:**` line | **prose** (terminal invocation) |
| 13 | `pause-safely` | “You own a clean stop… explicit only” (PB:3) | WR:29 “Parking work safely mid-flight”. CS coupling prose: `phase-undo` entry lists this PB (CS:993) + `wip:` commit adaptation (CS:1000,1009). ROUTER `phase-undo` workbook string is CS-only (ROUTER:321-323). | In-flight work at a safe boundary; explicit pause request (PB:3,5) | Reply (PB:10): loop position, on-disk paths, commits/tree state, first resume action; resume note file (PB:8) | **prose** (CS coupling) |
| 14 | `perf-issue` | “You own the measurement story… Tie every fix to a measurement” (PB:3) | WR:15 “Latency, throughput, or resource regression”. SKILL prose route (SKILL:69). PB:23 routes sustained work to `hillclimb.md`. No REG leg / ROUTER entry | Measured slowness + baseline trace via control skill (PB:7); `benchmark-checklist` vetting (PB:7) | Reply (PB:25): baseline, post-fix, delta, artifact path; measurement cited in PR (PB:19); Opening a PR (PB:21) | **prose** (SKILL:69) |
| 15 | `prototype` | “You own the design decision, not the code… throwaway instrument” (PB:3) | WR:20 “Throwaway spike to settle a fork”. SKILL prose route (SKILL:69) + suite `spike-prototype` (SKILL:103). ROUTER workbook names path (ROUTER:240). CS coupling (CS:657). REG leg of `spike-prototype` (REG:577) | A named decision the prototype exists to settle; none → route to Feature (PB:7 step 1) | Reply (PB:14): variants, evidence (screenshots/observed output), tradeoffs, recommendation, scratch path; decision handed to Feature (PB:12) | **wired** (spike-prototype) |
| 16 | `refactoring` | “You own the contract. The structure changes. The behavior does not” (PB:3) | WR:13 “Behavior-preserving restructure or cleanup”. SKILL prose route (SKILL:69, “refactor”). No REG leg / ROUTER entry | Behavior contract pin before moving structure (PB:7 step 1: characterization test/snapshot/equivalence harness) | Reply (PB:16): structure changed, pin held, equivalence proof, reader-load delta, shipped vs reverted; Opening a PR (PB:14) | **prose** (SKILL:69) |
| 17 | `runtime-forensics` | “You own the diagnosis. Instrument the live process… deliverable is a cited diagnosis, not a fix” (PB:3) | WR:18 “Live-process or production-state diagnosis”. No SKILL/CS/ROUTER/REG coupling; PB terminal hands back to Bug fix/Perf (PB:11) | Live symptom (leak/spin/glitch) + live signal captured via control skill (PB:7) | Reply (PB:11): signal, reduced finding, mechanism proof, source location, artifact paths; no fix unless asked | **unreachable** (WR-prose only) |
| 18 | `session-pickup` | “You own the resume point. Read the prior trail, don't redo it” (PB:3) | WR:28 “Resuming interrupted work in this repo”. ROUTER workbook names path (ROUTER:280). SKILL suite `resume-pickup` (SKILL:106). REG `resume-pickup` has `playbooks: []` + stale ww_note (REG:379-383) — see F-3 | Prior trail: local transcript / cloud-agent URL / pushed branch (PB:5) | Reply (PB:11): where prior agent stopped, inherited vs redone, resume point, outcome; remaining work routed onward (PB:10) | **wired** (resume-pickup; registry leg missing) |
| 19 | `shipping` | “You own what lands… land only the verified run from the root” (PB:3) | WR:26 “Landing a green stack”. CS watch-vs-land prose (CS:30,143). ROUTER `ci-ship` workbook “(shipping playbook; watch-vs-land: landing wins)” (ROUTER:87). REG first leg of `ci-ship` (REG:125) | Stack of PRs, each needing an independent verifier verdict (PB:5 step 1: PASS/PASS+NOTES/FAIL per PR) | Reply (PB:12): verified run + ceiling, per-PR verdict+author, landed+confirmation, next gap | **wired** (ci-ship; named playbook, no path in ROUTER string) |
| 20 | `trace-forensics` | “You own the diagnosis from the artifact… capture already exists… don't re-run it” (PB:3-5) | WR:19 “Post-hoc log, trace, or dump analysis”. Distinct-from-runtime-forensics stated PB:5. No other omp coupling | Existing captured artifact (cpuprofile/trace/spindump/heapsnapshot), PB:5 | Reply (PB:14): artifact+format, reduced finding, source location, paths, paired-capture confirmation; hand back to Bug fix/Perf (PB:12) | **unreachable** (WR-prose only) |
| 21 | `visual-parity` | “You own pixel-exact equivalence. The baseline is the spec” (PB:3) | WR:21 “Screen or output must match a reference rendering”. No SKILL/CS/ROUTER/REG coupling found | Baseline visual-regression harness established before migration (PB:5 step 1 — blocking prerequisite) | Reply (PB:11): components migrated, per-component diff result, harness location, remainder; Opening a PR per component (PB:9) | **unreachable** (WR-prose only) |
| 22 | `worktree-cleanup` | No bold head; step 1 is snapshot+audit (PB:3). Deletes user state — “the gates above are the review” (PB:11) | WR:30 “Reclaiming worktrees after merged or abandoned work”. No other omp coupling | `df -h /` snapshot + `scripts/worktree-audit.sh` output (PB:3); pinned/active chat set from user/sidebar (PB:4) | Reply (PB:12): disk before/after, pruned worktrees, one-line reason per held-back item | **unreachable** (WR-prose only) |

Verdict tally: wired 3 (`prototype`, `session-pickup`, `shipping`) ·
leg 5 (`autonomous-run`, `babysit`, `bug-fix`, `feature`,
`multi-phase-plan`) · prose 5 (`investigation`, `opening-a-pr`,
`pause-safely`, `perf-issue`, `refactoring`) · unreachable 9
(`authoring-a-skill`, `autopilot-full`, `autopilot-stack`, `eval`,
`hillclimb`, `runtime-forensics`, `trace-forensics`, `visual-parity`,
`worktree-cleanup`). Total 22.

## omp-plugin workbook docs (`omp-plugin/docs/*workbook*`)

These are Omp-native verification workbooks — distinct from the 22
playbooks above. Each is the declared leg of one registry tool.

| Doc | Tool leg (REG) | Inputs (as stated) | Output / verdict (as stated) |
|---|---|---|---|
| `omp-plugin/docs/workbook-routing.md` | Fallback target of ROUTER `fallback` entry + REG `workbook-select` (REG:268-282 `entry_point` refs this doc at REG:278) | Task shape (WR:10-33 table) | Matched playbook path, or figure-it-out (WR:37). Precedence: suite first, workbook second, figure-it-out last (WR:53-57) |
| `omp-plugin/docs/readiness-workbook.md` | `plugin-review` (REG:786) | Plugin under review, marketplace context, review record location (doc “Inputs” table, head) | Per-item pass/fail/unreviewed with evidence; verdict READY / NOT READY / INCOMPLETE; record filed under `.gsd/plugin-review/` |
| `omp-plugin/docs/forge-acceptance-workbook.md` | `verify-forge` (REG:710) | Target project, known-good build, generated skill path, evidence dir (doc “Inputs”, head) | Steps 1–7 evidence verdicts; PASS / FAIL / PARKED; record filed under `.gsd/verify-forge/` |
| `omp-plugin/docs/ui-review-workbook.md` | `ui-review-loop` (REG:630), shared capture format with `ui-contract` | Phase/surface scope, UI-SPEC contract if any, capture run location (doc “Inputs”, head) | 6-pillar records (grade 1–4 with capture pointer, or INCONCLUSIVE+reason); review complete/incomplete; record filed under `.gsd/ui-review-loop/runs/<run_id>/` |

Leg mechanism (how a workbook blocks completion): registry
`verification.playbooks[] + verification.artefacts[]` are derived as the
entry's legs (`omp-plugin/scripts/runner.py:338`,
`omp-plugin/scripts/workbook_verifier.py:11-16`); a run reaches done only
on an evidenced pass verdict from the declared leg (SKILL:120).
`omp-plugin/scripts/workbook_verifier.py` + `tests/test_workbook_verifier.py`
are the verifier script and its tests (glob `**/*workbook*`).

## Cross-playbook invocation graph (PB-internal, stated)

- Terminal **Opening a PR**: `feature.md:17`, `bug-fix.md:13`,
  `perf-issue.md:21`, `hillclimb.md:19`, `refactoring.md:14`,
  `visual-parity.md:9`, `authoring-a-skill.md:8` — self-declared
  “invoked at the end of every other playbook” (`opening-a-pr.md:3`),
  though 13 playbooks do not invoke it.
- `prototype.md` ← `multi-phase-plan.md:6` (settle open questions first);
  prototype hands its decision to Feature (`prototype.md:12`).
- `autonomous-run.md` wake mechanism borrowed, stop rule not borrowed:
  `hillclimb.md:16`. Perf mantras borrowed, stop rule not: `hillclimb.md:10`.
- `babysit.md` invoked by `autopilot-full.md:8` (owners babysit to green);
  `shipping.md` patch-id rule cited by `autopilot-full.md:5`;
  `opening-a-pr.md` cited by `autopilot-full.md:8`, `autopilot-stack.md:6`.
- Hand-backs (no fix): `runtime-forensics.md:11` → Bug fix/Perf;
  `trace-forensics.md:12` → Bug fix/Perf issue; `investigation.md:12` →
  re-route to Bug fix/Feature if a code change follows;
  `session-pickup.md:10` → routed playbook owns the rest.
- Explicit non-starts: `opening-a-pr.md:9` “Opening a PR does not start a
  babysit”; `investigation.md:12` “No PR, no babysit”.

## Method / limits

- Whole-file reads of all 22 playbooks + 4 workbook docs; targeted greps
  for `playbooks/` paths and playbook names across `omp-plugin`
  (REG/ROUTER/runner/SKILL/CS/WR). `plugins/` untouched (read-only).
- “No coupling found” means: no hit in `omp-plugin/registry/tools.json`,
  `omp-plugin/scripts/suite_route.py`, `omp-plugin/scripts/runner.py`,
  `omp-plugin/skills/gsd-poteto/SKILL.md`, `omp-plugin/docs/command-suite.md`,
  `omp-plugin/docs/workbook-routing.md` for that playbook path/stem this
  pass. Cross-playbook (PB→PB) citations are listed separately and do not
  create Omp reachability.
- No gates/formatters run (assignment: skip gates). No files edited
  outside the two assigned discovery files.
