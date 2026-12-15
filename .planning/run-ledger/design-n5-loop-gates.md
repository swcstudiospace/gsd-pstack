# Design freeze n5 — phase loop / state / quality gates

Status: **FROZEN design** for the routing programme's loop layer. This file
reconciles with the proven runner implementation; it does not propose a
replacement loop. Locked inputs (HITL, wave brief): `canary_then_remaining`;
`planning_via_notion`; adopt-absolute 5/5 rubric (delivered scope, relevant
tests, unwaived quality gates, all-green CI on the merge commit, reviewed
risk+rollback); exactly one workbook/step strict HITL tie-break; scoring
rebalance (cues for all 62 tools, intent ≥2, single +5 name, threshold 2);
`workbooks=legs_plus_entries`; `parser=runner_first_token`;
`corpus=every_tool_positive_negative`. Read-only upstreams: `gsd-core/`,
`plugins/` (no edits). Discovery inputs: `discovery-{planning,skill,ci-quality,workbooks,external}.md`
in this directory; every load-bearing claim below carries `file:line`.

**Headline reconciliation:** the runner already implements single-writer
run state and verdict-gated completion (`runner.py:30-56`). The loop layer
*n5* adds only: (a) a containment guard for `roadmap_crud` (§3), (b) a
local concurrency check (§6), (c) a zero-mutation dry-run surface (§8),
(d) the frozen scoring/parser contracts (§2), and (e) stale-line cleanup
scope (§4). Everything else is existing behaviour, frozen as-is.

## 1. State model — runner states vs graph/phase states

Runner state machine is closed and code-defined, not conventional:
`TRANSITIONS` at `omp-plugin/scripts/runner.py:100-108` —
`selected→{running,blocked,failed,parked-hitl}`,
`running→{verifying,blocked,failed,parked-hitl}`,
`verifying→{done,running,blocked,failed}`, `parked-hitl→{running,blocked,failed}`,
terminal `done|blocked|failed` (`runner.py:99-108`, header `:58-60`).
Illegal transitions are refused before any write (`runner.py:451-461`).
Every transition is persisted **before** the work order for the new state
is returned (`runner.py:50-56`, `_persist` via `atomic_write_json`,
`runner.py:165-184`: temp file + fsync + `os.replace`).

State lives only under `<repo>/.gsd/`: `assert_state_path` refuses any state path resolving outside
`.gsd/` (`.planning/`, submodules, anywhere else) and is never a redirect
(`runner.py:147-162`); records live at `.gsd/<tool>/runs/<run_id>.json`
(`runner.py:186-187`). The runner is the only dispatch writer; the static
single-writer scan sanctions exactly `{run_record.py, verdict_gate.py}` as
run-record writers (`run_record.py:84-87`) and CI runs that scan
(`.github/workflows/ci.yml:102-103`). Lifecycle truth stays in `.planning/`,
written by GSD-Core's own writers; the runner never writes there and mints
no artefacts or verdicts itself (`runner.py:30-39`).

Mapping (frozen; the three vocabularies are never conflated):

| Runner (`.gsd/<tool>/runs/*.json`) | Graph/task layer | Phase/PR layer (`.planning/`) |
|---|---|---|
| _(no record)_ | task not yet dispatched | ROADMAP `- [ ] Phase N` (`roadmap_crud.py:33` progress model); no PR |
| `selected` | dispatched, work order issued | PR may be opened; phase still `[ ]` |
| `running` | worker executing work order | branch pushed; CI may be red/pending |
| `verifying` | verdict leg being produced | workbook checks + gates running |
| `parked-hitl` | tie/ambiguity awaiting human (exit 3, `runner.py:416-428`) | phase blocked on HITL decision |
| `done` | run completed **with recorded verdict only** (`runner.py:465-471`) | eligible for review/merge; phase is **not** complete |
| `blocked` / `failed` | terminal, record is the report (`runner.py:493-494`) | phase stays `[ ]`; failure recorded in notes |
| _(post-runner)_ | merged | ROADMAP `- [x] Phase N` **only after squash merge**; STATE COMPLETE claims follow merge, never precede it |

Rule: `done` (runner) ⇏ merged (phase). Two further gates sit between
them and are outside the runner: Muse review 5/5 and green `foundation`
on the merge commit (§5). The stale-line defects in §4 are exactly
violations of the last row (COMPLETE/pending-merge text written before
the merge it describes).

Reconciliation of the two verdict paths (do not rebuild either):
`runner.py:332-381` `validate_verdict` is the dispatch-side gate (leg ∈
tool's declared `playbooks+artefacts+ww_task`, `result=="pass"`, ≥1 check,
evidence = exactly one of `{command,exit_code:0}` or existing `{artefact}`).
`verdict_gate.py:4-24` + `workbook_verifier.py:12-27` are the leg-producer
side: workbook verifier runs the declared workbook's checks, hashes
evidence via `make_verdict`, and completes via `assert_completable`
(refusing no-verdict, foreign-workbook, tampered, fail, or check-less
verdicts, each with a distinct message). Frozen composition: the workbook
leg produces the verdict; the runner validates it again at `→done`. Both
must pass; neither is weakened.

## 2. Every-call pipeline (frozen)

```
intake ──► select_tool ──► dispatch (record+work order) ──► execute
        ──► verifying ──► verdict (workbook leg) ──► done / running(rework)
```

1. **Intake / first token (frozen target; GAP today).** Locked
   `parser=runner_first_token`: the first whitespace-delimited token, if it
   equals a registered tool name, selects that tool explicitly; the
   remainder is scored. Today there is no first-token parser: `score_tool`
   regex-searches the whole prompt and adds +5 for a name match *anywhere*
   (`runner.py:225-247`, name bonus `:237-240`), and `suite_route` does the
   same for suite entries (`suite_route.py:434-436`). GAP-n5-1: implement
   first-token extraction in `select_tool` only; scoring of the remainder
   unchanged. Explicit-name behaviour is preserved (`runner.py:251-268`:
   explicit always wins, mode `explicit`).
2. **Scoring (frozen rebalance; partially GAP).** Suite-linked tools score
   via `suite_route.score_entry` (`runner.py:228-236`); estate tools via
   registry `cues` (`runner.py:241-245`); single +5 name bonus
   (`runner.py:237-240`); threshold = `suite_route.CONFIDENCE_THRESHOLD`
   (`suite_route.py:418`, value 2 — matches locked threshold 2).
   Frozen rebalance: every one of the 62 tools carries ≥1 intent cue with
   weight ≥2 (today only 26/62 carry cues — discovery-skill §1/§7), the
   name bonus stays a single +5 (today: true in both scorers above), and
   below-threshold falls back to `workbook-select` (`runner.py:276-292`,
   `FALLBACK_TOOL` `:97`). Exact top-score ties in `suite_route` are
   `ambiguous`, never auto-picked (`suite_route.py:458-519`); in the
   runner, materially different rivals (different `kind` or `subagent`,
   `runner.py:249-250`) within `AMBIGUITY_MARGIN=1` (`runner.py:96`) park
   the selection (`runner.py:300-315`).
3. **HITL tie-break (exactly one workbook/step).** A parked selection
   returns exit 3 with a yield object asking one question (candidates +
   scores) and appends one `selections.jsonl` line — no run record, no
   work order (`runner.py:416-428`). The human's answer re-enters as an
   explicit `--tool` dispatch. There is no second tie-break layer and no
   auto-pick by registry order in the runner (registry order is only the
   sort stabiliser, `runner.py:271-274`).
4. **Dispatch / work order with workbook leg.** Non-parked dispatch
   persists the `selected` record (with selection mode/score/cues/
   rationale), appends the selection log, then returns the work order
   (`runner.py:431-450`). The work order carries the tool's
   `verification` block — playbooks (workbook legs) + artefacts +
   `done_check` + `ww_task` (`runner.py:385-401`; registry shape
   `tool_registry.py:65-67` per discovery-skill §1) — plus entry point,
   subagent, skills, termination/failure text, and `record_path`. Locked
   `workbooks=legs_plus_entries`: the legs declared in the registry entry
   *are* the workbook set for verdict purposes
   (`workbook_verifier.py:12-16` derives them via
   `verdict_gate.entry_workbooks`, the one derivation both sides share).
   Exit codes: 0 ok, 1 fallback, 3 parked (`runner.py:90-94,447-450`).
5. **Execute → verifying → verdict → record.** Caller transitions
   `selected→running→verifying` (each persisted first,
   `runner.py:451-474`); the workbook leg runs and produces a verdict
   (§1 reconciliation); `verifying→done` re-validates the verdict and
   refuses — leaving the record unchanged — on any evidence defect
   (`runner.py:465-471`, header `:40-48`). A failed leg routes
   `verifying→running` for rework (`runner.py:103`) or terminal
   `blocked`/`failed`. No completable verdict, no `done`: this is the
   existing workbook-blocks-completion behaviour, frozen unchanged.

Corpus obligation (locked `corpus=every_tool_positive_negative`): the
rebalance in step 2 is proven by, per tool, ≥1 positive prompt (selects
that tool) and ≥1 negative prompt (does not), as fixtures in the tool's
unittest + `--self-test`. Today 45/62 tools have no corpus positive
(discovery brief); GAP-n5-2, closed by the rebalance phase, not by n5.

## 3. `roadmap_crud` hazard — containment by guardrail (chosen)

**Hazard (proven).** The parser recognises milestones only via
`^## Milestone` (`roadmap_crud.py:30`) and phases only via `^### Phase N:`
(`roadmap_crud.py:31`); `parse_roadmap` builds `Milestone.phases` solely
from those headings (`roadmap_crud.py:165-190`). On the current ROADMAP,
headings exist only for phases 1–15; phases 16–28 exist solely as
Progress checklist lines (`.planning/ROADMAP.md:273-329`, discovery-planning
§2), and the Muse block is a `## Programme:` heading (`ROADMAP.md:315`)
that the parser swallows into the preceding milestone. Parsed max phase
is therefore **15**, while the document's true max is **28**.

`_sync_progress` (`roadmap_crud.py:272-284`) rebuilds each milestone's
`Progress:` block **from `milestone.phases` only**, discarding any
Progress entry with no heading. It is called on every write path:
add (`:582`), insert (`:604`), remove (`:629`), rename (`:654`, `:669`).
Running any write subcommand against the current ROADMAP would silently
delete Progress lines 16–28 (and the whole Muse block's checklist).
Confirmed statically; no write was run.

**Decision: guardrail, not deprecation.** Deprecating `_sync_progress`
would strand the tool's legitimate canonical-format documents (headings
for every phase) and its existing tests. Instead, refuse the sync when
the parse is provably poorer than the document:

- **Guard (in the write entry point, before any render/write):** compute
  `raw_max = max(N)` over all lines matching `^### Phase (\d+):` **or**
  `^- \[[ xX]\] Phase (\d+):` in the raw file text, and
  `parsed_max = max(p.num for p in doc.all_phases(), default=0)`.
  If `parsed_max < raw_max`, refuse every write subcommand
  (`add|insert|remove|rename`) with exit 2, message naming both numbers
  and the unmodelled range, leaving the file byte-identical. Read-only
  `list` is unaffected (it already exits 0 on empty docs,
  `roadmap_crud.py:777-779` per discovery-planning §8 — unchanged).
- If `raw_max == 0` (empty/bootstrap doc) the guard does not fire;
  bootstrap stays the existing synthesise-a-milestone behaviour
  (`roadmap_crud.py:550-562`). CI still fails empty ROADMAPs
  (`ci.yml:35`), so "guard silent + CI red" is the honest bootstrap state.
- **Test (required, must land with the guard):** (a) canonical fixture —
  headings 1–15 + Progress 1–15 — add/rename succeed and Progress is
  re-synced; (b) current-shape fixture — headings 1–15 + Progress to 28 +
  a `## Programme:` block — all four write subcommands exit 2 and the
  file bytes are unchanged; (c) empty fixture — `list` exits 0, guard
  silent. Until this test exists, **no `roadmap_crud` write may run
  against `.planning/ROADMAP.md`** (hand-edit or fix the parser model —
  modelling Progress-only phases is a separate, later phase).
- Adjacent rule (same phase): no future programme section may be added
  under a non-`Milestone` heading if `roadmap_crud` writes are planned
  for it, until the parser models it (discovery-planning C-7).

## 4. Stale-line cleanup scope (exact list; hand-edit phase)

Live-truth lines to fix (header/status/progress text — these assert
current state): 

| Location | Defect | Fix |
|---|---|---|
| `ROADMAP.md:277` | Phase 20 `[x]` yet "(pending merge…)" vs `STATE.md:3` merged | drop the pending parenthetical; cite the merged closeout PR |
| `ROADMAP.md:290-291` | "closeout PR is pending merge — not yet merged" | replace with merged record |
| `ROADMAP.md:306` | Phase 24 `[x]` yet "(pending merge…)" vs `ROADMAP.md:312-313` PR #59 merged `46e176b` | drop pending parenthetical |
| `STATE.md:3` | v6 clause "this closeout PR pending" contradicts `STATE.md:5` | pending → merged (PR #59) |
| `STATE.md:4` | session anchor still on `feat/core-v6-closeout` branch | update to current session/branch truth |
| `STATE.md:5` | "PRs #1–#59 merged" omits PR #60/#61/#62 named in same bullet/HEAD | extend range to #62 |
| `STATE.md:6` | Branch `feat/core-v6-closeout` (this closeout PR) — stale at `main` HEAD | update |
| `STATE.md:237` | dangling ref `.planning/phases/08-tests-ts/SUMMARY.md` (actual `08-01-SUMMARY.md`) | correct path (would fire `missing_state_ref` if `planning_health` ran on-tree; discovery-planning C-6) |

Frozen-history lines **not** rewritten (decision blocks are the audit
trail; amend by superseding note only): `STATE.md:422-424` (decision 25f)
and `STATE.md:472-475` (decision 26e) "pending merge at time of writing"
were honest when written. Cleanup adds one errata sentence per block
("superseded: PR merged, see header") rather than editing the frozen text.

Explicitly out of cleanup scope (needs own HITL, do not silently fix):
`ROADMAP.md:322-329` — Phase 27 listed twice (interim `[x]` + live `[ ]`)
and out of order (27-interim before 26). Renumbering there is a schedule
decision, not a stale-line fix.
## 5. Quality gates per phase

Foundation step list is exact and frozen by `.github/workflows/ci.yml`
(single job `foundation`, `ci.yml:16-18`); step names/lines: Check out
`:20` · Install Python dependencies `:27` · Planning frontmatter presence
`:30` · Submodule entries `:40` · Shell syntax `:50` · Upstream plugin
presence `:62` · Core tools guard `:66` (29 script `--self-test`s +
`catalog_lint.py --repo .` `:99`) · Registry validation `:100-101` ·
Single-writer scan `:102-103` · Unit tests `:104-109`
(`python3 -m unittest discover -s tests`) · Set up Node 22 `:110-115` ·
TypeScript twin self-test `:116-117` · Quality gate self-test `:118-119` ·
Quality gate YAML `:120-121` · Quality gate secrets `:122-123` · Quality
gate links `:124-125` · Repo-relative markdown links `:126-156`. No
Greptile step exists in any workflow (discovery-ci-quality §1). Required
checks on `main` are `foundation` and `Ultrathink Muse Review` (live
branch protection, discovery-ci-quality §2); merges are squash
(discovery-ci-quality §3).

| Phase stage | Gates that must be green | Evidence |
|---|---|---|
| Design/spec freeze (this file) | file:line grounding; no gate/formatter run in design phase | this ledger |
| Implementation PR | full `foundation` on PR head (all 17 steps); tool `--self-test` + unittest per AC; zero-new-violation (below) | CI run on head SHA |
| Review | Muse review **5/5**, adopt-absolute rubric (below); required checks only, no bypass | `Ultrathink Muse Review` check (`muse-review.yml` job `muse-review`, driver fix-loop to 5/5 `:321`) |
| Merge | squash merge only; **CI green on the merge commit** — re-verify `foundation` on the resulting SHA; red merge commit ⇒ fix-forward PR | post-merge CI on merge SHA |
| Closeout | ROADMAP `[x]` + STATE COMPLETE only now (§1 last row); §4 stale lines swept in same PR | ROADMAP/STATE diff |

- **Zero-new-violation rule (new, frozen here).** `quality_gate.py`
  yaml/secrets/links (`ci.yml:120-124`) scan the whole tree; pre-existing
  findings must not block unrelated work, and must never grow. Rule: a
  PR's gate output may contain no finding whose `(file, rule)` pair is
  absent from the merge-base output. Target implementation is a
  base-vs-head differ over each checker's JSON (per-rule counts flat or
  decreasing); until it exists, enforcement is procedural: record the
  base count in the PR body and compare — labelled procedural, not
  automated. Decreasing is always allowed; increasing fails that PR.
- **Waiver = HITL only, and 5/5 absolute makes waiver merge-blocking.**
  Merge gate is PR + Muse 5/5 + green CI, "never overridable"
  (`STATE.md:84-85` decision 7; reaffirmed `STATE.md:259-261` "no waiver").
  Frozen consequences: (a) a waived non-merge gate is recorded with the
  human decision, exact `(file,rule)` waived, and expiry/follow-up —
  silent waivers do not exist; (b) no waiver can waive 5/5 or a red
  required check (branch protection requires them) — such a waiver makes
  the PR unmergeable until fixed or the protection rule is human-changed;
  (c) under adopt-absolute a waiver also fails "all-green CI on merge
  commit", so a waived merge is reported as a contradiction, never a
  pass. Unrun legs are `simulated`/`unavailable`, never passed
  (REQUIREMENTS.md honesty rules).
- **Adopt-absolute 5/5 rubric mapping:** delivered scope = PR diff ⊆
  frozen scope; relevant tests = AC-mapped unittests + `--self-test`;
  unwaived quality gates = zero-new-violation with no open waiver;
  all-green CI on merge commit = post-merge `foundation`; reviewed
  risk+rollback = Muse review text naming risk and squash-revert path.

## 6. Concurrency

- **CI (existing):** `concurrency:` group per workflow+ref,
  `cancel-in-progress: true` (`ci.yml:12-14`); Muse workflow likewise
  per-PR (`muse-review.yml:52-54`).
- **Local (no lock exists today):** no `*lock*`/`*.pid` under `.planning/`
  or `.gsd/` (discovery-planning §9). Frozen minimal design — **runner
  records as lock evidence, no new lockfile scheme:**
  1. Before `dispatch`, scan `.gsd/*/runs/*.json` (same glob as
     `find_run`, `runner.py:190-194`) for a record of the **same tool** in
     a non-terminal state (`selected|running|verifying|parked-hitl`,
     `runner.py:99-104`).
  2. If one exists, refuse dispatch (yield shape: existing run id, last
     transition, `next_allowed` per §7). Caller must transition/resume
     that run first; deliberately no force flag in this design.
  3. Other tools' records do not block (parallel tools are the point).
  4. **Known residual (accepted, recorded):** scan-then-dispatch race —
     two simultaneous dispatches can both pass the scan.
     `atomic_write_json` (`runner.py:165-184`) prevents torn records, not
     double-dispatch. Closing it needs `O_EXCL` create; named follow-up,
     not claimed solved.
  - **Test:** fixture non-terminal record for tool X → dispatch X refused
    naming existing run; dispatch Y proceeds; terminal-only X records →
    dispatch X proceeds.
## 7. Resume semantics (verified contract — existing, frozen)

`runner.py resume --run ID` (alias `status`, `runner.py:680-686`) is a
**pure read**: loads the record via `find_run` and reports status,
terminal/interrupted flags, last transition, transition count, whether a
verdict is recorded, what is *owed*, and `next_allowed`
(`runner.py:480-507`). Owed-by-state is already exact:
`selected`→start or fail it; `running`→verify the work's real state
before `verifying`; `verifying`→re-run the declared leg and submit its
verdict; `parked-hitl`→human decision owed; terminal→nothing automatic
(`runner.py:488-496`). Frozen rules: (a) resume never transitions and
never invents progress (`runner.py:54-56`); (b) caller acts per
`next_allowed` (`runner.py:101-108`), with `parked-hitl→running`
(`runner.py:104`) the only exit from a park, carrying the HITL decision
as the transition note; (c) a `verifying` resume re-runs the leg (§2
step 5) — a recorded verdict (`verdict_recorded`, `runner.py:502`) is
re-validated, not trusted blind; (d) unknown/corrupt/ambiguous run ids
are hard errors from `find_run` (`runner.py:190-202`), never an empty
"nothing owed".

## 8. Dry-run contract (chosen surface)

**Facts.** The runner has **no** dry-run flag (parser
`runner.py:660-686`: only `dispatch|transition|resume|status`; grep for
dry over `runner.py`/`suite_route.py`/`suite_route.ts` → no hits). Real
`dispatch` always mutates: persists the record and appends to
`.gsd/_dispatch/selections.jsonl` (`runner.py:439-449`); even the parked
path appends a selection line (`runner.py:416`). `suite_route --explain`
without `--log` mutates nothing (prints `route_with_selection` JSON,
exit 0/1 by entry; `--log` via `append_selection_log` `:539-547` is the
only write path) — but covers only suite-linked entries, not runner
cue-scoring over all 62 tools.

**Decision: add `runner.py dispatch --dry-run`; interim sanctioned
preview is `suite_route --explain` (suite-linked only).** Contract:

1. `--dry-run` runs `select_tool` (§2) and returns `{selection,
   work_order_preview:{tool, verification legs, entry_point},
   would_persist:false}`. It MUST NOT call `_persist` or
   `_append_selection_log` on any path — including `parked`.
2. Exit codes mirror real dispatch: 0 explicit/autonomous, 1 fallback,
   3 parked (`runner.py:90-94,428,450`). No `run_id`/`record_path` minted.
3. The §6 lock scan is advisory-only in dry-run: reported as
   `lock_holders:[…]`, never a refusal.
4. **Test (must land with the flag):** tempfile repo; assert `.gsd/`
   tree byte-identical (or absent) before/after `dispatch --dry-run`
   for explicit, autonomous, fallback, and parked modes, with correct
   exit codes; plus a following real dispatch creates exactly one
   record. Until landed, never claim runner-level dry-run exists.

## 9. Gap register (later phases, not n5)

| ID | Gap | Frozen by | Closed in |
|---|---|---|---|
| GAP-n5-1 | first-token parser absent (§2.1) | `parser=runner_first_token` | scoring phase |
| GAP-n5-2 | 45/62 no corpus positive; 12 cue-less; 20 sub-threshold (§2.2) | rebalance + corpus locks | scoring phase |
| GAP-n5-3 | `roadmap_crud` guardrail+test absent (§3) — ROADMAP writes frozen until landed | §3 | roadmap phase |
| GAP-n5-4 | local lock scan-based, TOCTOU residual (§6.4) | §6 | runner hardening (optional) |
| GAP-n5-5 | runner dry-run absent (§8) | §8 | runner phase |
| GAP-n5-6 | zero-new-violation differ procedural until automated (§5) | §5 | CI phase (optional) |

Method: static reads/greps only; no gates, formatters, or suites run
(per assignment). `gsd-core/` and `plugins/` untouched.

