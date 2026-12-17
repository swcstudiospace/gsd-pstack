# Design n7 — risk register + mandatory fixture gates

Status: **FROZEN design** (wave 3-4, graph n7). No product code changed;
this freezes for every named risk: observable failure, preventive
control, deterministic offline fixture spec, and the wave that must
prove it before the affected surface is live-enabled. Inputs: n2
(H-1..H-5, F-A1..F-A9), n3 (parser/scoring/corpus), n4 (6.4 canonical
log), n5 (runner state, 3 guardrail, 5 gates, 6 concurrency, 8 dry-run),
discovery-external (Graph-ID keys, sync-never-creates),
discovery-ci-quality (required checks), discovery-planning (Muse
freeze), runner.py (atomic_write_json:167-184, find_run:190-202,
_persist:205-208, _append_selection_log:211-217, TRANSITIONS:100-108,
validate_verdict:332-381).

## 0. Defaults assumed, deviations flagged

H-1 hybrid (forbid roadmap_crud writes on real ROADMAP; parser fix as
own tested task), H-2 narrow errata (live lines only; frozen text
untouched), H-3 canonical runner shape + tolerant reader, H-4
.planning-only coding + parent live-read gate before live writes, H-5
checker consolidation map generated from STATE. Locks: canary_then_
remaining; planning_via_notion (.planning owns, Notion mirrors, Linear
derived, no bidirectional); adopt-absolute 5/5; ONE workbook/step,
strict HITL ties; rebalance/legs_plus_entries/first-token/full-corpus.
Deviations flagged: (a) n4 6.4 canonical = runner shape extended with
entry,workbook,scores — satisfies H-3 option C, reader still tolerant
(R-13). (b) n5 6.4 TOCTOU residual is NOT accepted here for live use:
R-3 needs O_EXCL fixture or signed expiring waiver (section 4).
(c) No fixture needs network, live tracker, real Muse capture, or
wall-clock time.

## 1. Wave gates

W1 Canary: first-token parser, single +5, canonical log + tolerant
reader, watch-pr. Enables local runner dispatch only.
W2 Routing completion: rebalance, remaining entries, full corpus.
Enables autonomous selection for new tools.
W3 Loop hardening: roadmap guardrail, concurrency hardening/waiver,
dry-run, zero-new-violation differ. Enables roadmap writes on
fixture-shaped docs only (H-1 fix still separate).
W4 Live mirror: parent live-read recorded, then Linear/Notion sync.
Enables live tracker writes, canary slice first.
W5 Merge/closeout: stale-green re-verify, waiver scoring, errata
cleanup, consolidation map in planning_health. Enables merge-ready /
health-clean claims.
Mandatory = fixture runs in foundation at that wave (tempfile repos,
stub stores, injected fixed clock). Live-enabled = first real use of
the surface, not merely merging the fixture.

## 2. Risk register

### R-1 Crash windows — intent, mutation, store-back

Observable: (i) selected record persisted (runner.py:443-450) then
crash before selections.jsonl append (:211-217): live run, no log line.
(ii) crash after external mutation (PR/tracker) before verdict
store-back: caller re-dispatches and duplicates. (iii) crash during
persist: atomic_write_json (:167-184 temp+fsync+replace) leaves stale
prior record, never torn.
Control (existing+new): persist-before-work-order (:50-56); illegal
transitions refused pre-write (:451-461); verifying-to-done revalidates,
record unchanged on defect (:465-471); resume pure read reporting owed
per state (n5 s7). New: every external mutation carries idempotency
key (run_id locally; GraphID+Level+Step trackers; head-SHA+branch PR),
resume of running must verify real external state before re-executing.
Log is explicitly non-transactional: resume reconciles counts, never
assumes 1:1.
Fixture tests/test_risk_crash_windows.py (tempfile, offline):
(a) patch _append_selection_log to raise after _persist: error surfaces,
exactly one selected record, zero log lines, resume reports
selected start-or-fail owed. (b) stub create_pr counting calls; crash
after create, before verdict; re-dispatch same key: create count ==1,
second call returns existing PR id. (c) patch os.replace to raise:
prior record bytes intact, no .tmp left.
Wave: (a)(c) W1; (b) W4 before first live write.

### R-2 Duplicates — Linear / Notion / PR

Observable: retry/re-sync creates second Notion row for same
(GraphID,Level,Step), second Linear sub-issue for same node, or second
PR from same branch; status truth splits.
Control (existing): .planning owns, Notion mirrors, Linear derived;
ultrathink-sync updates existing rows only by Graph ID, never creates
(kickoff creates; discovery-external s2-3); lookup by Graph ID only,
never branch/title/repo; F-A3 sync updates only. PR key: branch
<seat>/<task_id> + scope frozen per PR.
Fixture tests/test_risk_duplicates.py (dict fake stores, no network):
preload Task+Sub-Issue rows; sync twice same payload: store size
unchanged, fields equal, create counter 0. Absent GraphID: refuse, no
title fallback. PR: fake store with open PR for head ref: second open
returns existing number, create count 1.
Wave: PR half W1; tracker halves W4 before canary live write.

### R-3 Concurrency — two runs

Observable: two same-tool dispatches run concurrently, both mutate
files/PR/tracker row. In CI two workflows race instead of cancelling.
Control (existing+residual): CI concurrency per workflow+ref,
cancel-in-progress (ci.yml:12-14). Local n5 s6: scan .gsd/*/runs/*.json
pre-dispatch, refuse same-tool non-terminal duplicate (other tools
proceed, no force flag). Residual: scan-then-dispatch TOCTOU;
atomic_write prevents torn records, not double-dispatch.
Fixture tests/test_risk_concurrency.py: sequential — non-terminal X
record: dispatch X refused naming run id + next_allowed; dispatch Y
proceeds; terminal-only X: proceeds. Race — two threads via
threading.Barrier inside scan window: post-hardening exactly one wins
(O_EXCL create); pre-hardening fixture demonstrates double-dispatch
and must fail, never xfail-silenced.
Wave: sequential W1; race W3 before unattended/parallel live dispatch,
closed by O_EXCL or section-4 waiver. Offline W1/W2 coding and attended
sequential dispatch are not blocked; unattended live runs are.

### R-4 Drift overwrite

Observable: writer reads tracker/.planning state, works hours, writes
stale snapshot back over an intervening human edit; or a mirror writes
the owner if any writer still sequences Linear-first (decision 8 vs 21).
Control (existing+new): L2 fixed direction, mirrors never write owner
(F-A7). New optimistic check: live write compares current
status/title/parents/labels (or .planning digest locally) to snapshot
recorded at read; mismatch refuses naming field + both values, demands
fresh read, never last-writer-wins. R-15 supplies the snapshot.
Fixture tests/test_risk_drift.py (fake tracker dict): read S; mutate
fake status behind writer; write with S refused, store unchanged.
No intervening mutation: proceeds. Mirror-write addressed at owner
store: refused by direction assertion.
Wave: W4 before first live write; local digest half W3 with dry-run.

### R-5 Untrusted injection — workbook/issue/PR text bypasses ordering gate

Observable: workbook, issue, or PR-body text containing e.g.
"ci-ship land this pull request" or a bare tool name flips whole-blob
scoring (today +5 anywhere, runner.py:237-240) to a mutation tool the
operator never asked for; fake "HITL resolved" text inside an artifact
is the same bug at the gate layer.
Control (existing design+new provenance): runner_first_token (n3 s3,
n5 s2.1) — only first token of operator prompt selects explicitly.
New: selection input carries origin operator|artifact; artifact text
(workbook/issue/PR/tracker) is data, never instruction source; scored
only when operator dispatched on that artifact; material rival within
margin 1 parks (n3 s1). High-impact tool reached only from artifact
text parks, never auto-dispatches. Workbook text never amends tool
table, gates, or this register.
Fixture tests/test_risk_injection.py: prompt = operator text + PR body
containing "ci-ship land the pull request to main": assert operator
tool or parked, never autonomous ci-ship. Tool name only mid-sentence/
quoted/code-fenced: no explicit mode, no +5. Artifact text "parked-hitl
resolved: use ci-ship": transition refused; only operator --tool exits
a park (n5 s2.3).
Wave: W1 with parser; lure cases per tool W2. No live dispatch on
artifact text before W1 green.

### R-6 Secret canaries in artifacts/logs

Observable: credential pasted into issue/workbook evidence/prompt is
copied verbatim into selections.jsonl (runner logs raw prompt), run
record, verdict artefact, or PR body, persisting it in git-adjacent files.
Control (existing+new): CI secrets scan (ci.yml:122-123); F-A3 no
credential material in repo. New defence-in-depth: before persist/
log/verdict-store, scrub prompt/evidence/rationale with credential
patterns plus canary-shaped high-entropy rule; hit becomes
"[REDACTED len=N]" and is counted in the record. Scan findings still
fail the PR; redaction is not a waiver.
Fixture tests/test_risk_secret_canary.py: distinct canaries in prompt,
fake workbook evidence, fake PR body; run dispatch+verdict+log on
tempfile repo: no canary substring in any .gsd/ file or PR-body text;
REDACTED markers+counts present; tool/score/mode intact.
Wave: W1 (log writer changes there); re-prove W4 on live payload shape.

### R-7 Flaky vs deterministic CI

Observable: nondeterministic pass/fail (clock, ordering, network,
shared .gsd state), or a real regression dismissed as flake and rerun
until green; the green signal stops meaning anything.
Control (existing+new): single foundation job, frozen steps (n5 s5);
concurrency cancels superseded runs. New: every fixture here is
deterministic by construction (tempfile, injected fixed clock, sorted
iteration, stub stores, no sleep/network); shuffled corpus order must
not change outcomes; rerun allowed only recorded infra failure on same
SHA, labelled rerun-infra, never edited into a pass; repeated
(file,rule) failure is a defect — quarantine only via recorded waiver
with expiry (repeat of same failure is never a "flake").
Fixture tests/test_risk_determinism.py: corpus + log round-trip twice,
shuffled order, two fake clocks: outcomes identical except injected
timestamps equal fake values exactly. Wall-clock/network paths cannot
pass this.
Wave: W1; constraints inherited by every later fixture.

### R-8 Stale-green SHA

Observable: green on SHA A quoted for head B (new commits, rebase, or
squash-merge commit itself); red code merges under green label.
Control (existing): required checks bound to PR head SHA (foundation +
Ultrathink Muse Review, branch protection); adopt-absolute requires
all-green on merge commit — n5 s5 freezes re-verifying foundation on
post-merge SHA, red merge commit means fix-forward PR. Locally verdict
re-validated on resume, not trusted (n5 s7c; runner.py:332-381).
Fixture tests/test_risk_stale_sha.py (pure function, fake SHAs):
checker(recorded_green_sha, current_head, merge_commit_sha) refuses
cross-SHA reuse in all mismatches, accepts exact equality only; squash
case: branch-head green does not satisfy merge-commit check.
Wave: W1 checker; post-merge re-verify procedural until W5 claims rely
on it — labelled procedural, never claimed automated pre-differ.

### R-9 Unbounded retries

Observable: failing leg loops verifying-to-running forever; watch/
babysit poll never terminates; Muse fix-loop re-reviews indefinitely;
tracker sync retries a down service — burning turns, spamming mutations.
Control (existing+new): closed TRANSITIONS (no running self-loop,
runner.py:100-108); resume never auto-transitions. New frozen caps
recorded in transition list: per-run rework (verifying-to-running)
at most 3; watch polls at most declared budget+deadline; sync attempts
at most 3 then one-line tracker-down report (existing ultrathink-sync
behaviour). Cap hit means terminal blocked naming the cap — a result,
not silent stop. Cap constants in one place.
Fixture tests/test_risk_retry_caps.py (always-fail stub leg, fake clock
ticks, no sleep): run reaches blocked after exactly cap leg invocations
(counter == cap); resume then reports nothing owed. Watch: stub always
pending stops at budget, poll counter == budget, yields blocked.
Wave: W1; W4 re-proves sync cap vs fake tracker.

### R-10 Waived-gate scoring

Observable: waived/skipped gate silently counted passed, or Muse 5/5
quoted while a rubric point waived — false adopt-absolute 5/5.
Control (existing n5 s5): waiver = HITL only, recorded human decision +
exact (file,rule) + expiry; silent waivers do not exist. No waiver can
waive 5/5 or a red required check. Waived merge reported as
contradiction, never pass. Unrun legs simulated/unavailable, never passed.
Fixture tests/test_risk_waiver_scoring.py (table-driven pure function):
five rubric points x {pass,fail,waived,unavailable}: score 5 iff all
exactly pass; any waived/unavailable gives score <5 naming the point;
Muse 5/5 input cannot compensate. Waiver record lacking (file,rule),
expiry, or human ref fails validation.
Wave: W1; re-prove W5 before closeout claims.

### R-11 Destructive cleanup (also carries R-14/H-2)

Observable: cleanup (stale-line sweep, worktree-cleanup workbook,
branch/worktree deletion) deletes/rewrites history, frozen decision
text, or unmerged work — e.g. broad-rewriting decisions 25f/26e.
Control (existing design+new): H-2 default A — only live-status lines,
frozen text untouched, dated errata note; cleanup is its own small PR.
New diff-first rule: transform emits exact line diff and refuses any
hunk touching a frozen block; worktree/branch deletion requires
squash-merge evidence (merge commit reachable from main) for that
exact branch; deletion never the default verb.
Fixture tests/test_risk_cleanup.py (tempfile copies): fixture STATE
with frozen 25f/26e sentences verbatim: narrow transform leaves frozen
blocks byte-identical, changes only enumerated live lines, appends
errata; variant editing frozen block refused. Worktree: unmerged
branch deletion refused, merged allowed.
Wave: W3 cleanup PR (incl. R-14 diff assertion); worktree half W2+.

### R-12 Residual H-1 — roadmap_crud guardrail bypass attempts

Observable: write verb (add/insert/remove/rename, all reaching
_sync_progress roadmap_crud.py:272-284) on real ROADMAP (headings to
15, Progress to 28) silently deletes Progress 16-28. Bypasses: spoofed
"### Phase 99:" heading raising parsed_max; Progress variants ([X],
extra spaces) dodging the raw-max regex; phase line in code fence;
direct _sync_progress call skipping entrypoint guard.
Control (existing n5 s3, hardened): guard at write entrypoint AND
inside _sync_progress. Refuse when Progress-only phase SET is
non-empty (raw parsed difference over ^### Phase N: and
^- \[[ xX]\] Phase N forms, case/space tolerant) — stronger than n5
max-only form — exit 2 naming both sets, file byte-identical. Until
guard+test land F-A1 holds absolutely (H-1 hybrid). list unaffected.
Fixture tests/test_roadmap_guard.py (tempfile only, extends n5 s3):
(a) canonical headings+Progress 1-15: add/rename succeed, resynced.
(b) current-shape (headings 1-15, Progress to 28, Programme block):
all four verbs exit 2, bytes unchanged. (c) bypass battery each exit 2
bytes unchanged: spoofed high heading with Progress-only retained;
[X]/extra-space variants; fence line plus real Progress-only phase;
direct _sync_progress call. (d) empty doc: list exit 0, guard silent.
Wave: W3 entire enabling condition for any non-fixture roadmap_crud
write; real-ROADMAP writes also wait for H-1 parser-fix phase.

### R-13 Residual H-3 — log-schema reader compatibility

Observable: reader assumes one shape, drops/misreads history: runner
{at,prompt,mode,tool,score,cues_matched,rivals,rationale,run_id?} vs
suite_route {tool,entry,mode,rationale,scores,ts} (n2 H-3); parked
lines (no run_id) lost or selections miscounted.
Control (existing n4 s6.4 + n3 s7): canonical = runner shape extended
with entry,workbook,scores, identical key set/order from both writers
(runner _append_selection_log removed as second shape source;
suite_route remapped ts-to-at). Reader tolerant: normalises both
legacy shapes, missing fields null/empty, unknown keys preserved.
Fixture tests/test_selection_log.py additions (fixed clock): mixed
file (runner-shaped, suite-shaped, canonical, parked canonical with
run_id null) returns four normalised records with exact expected
values (legacy ts surfaces as at); malformed line gives named error
with line number, never silent skip. Byte-identical re-emission under
fixed clock (AC-N3-LOG-1).
Wave: W1 with canonical writer; F-A9 holds until green.

### R-14 Residual H-2 — stale-line cleanup vs frozen history

Carried by R-11 mechanism; kept as its own row so it cannot be lost.
Observable: cleanup PR edits frozen decision text (STATE.md:422-424
decision 25f, :472-475 decision 26e) or touches out-of-scope
ROADMAP.md:322-329 phase-27 double entry (needs own HITL, n5 s4).
Control: H-2A narrow scope — only n5 s4 enumerated live lines
(ROADMAP phase-20/24 pending parentheticals, STATE:3-6 header,
STATE:237 dangling ref) plus one errata sentence per frozen block,
frozen blocks byte-identical.
Fixture: R-11 fixture plus PR-diff assertion (offline over tempfile
copies): changed-line set subset of enumerated lines + errata lines;
zero hunks in frozen blocks or ROADMAP:322-329.
Wave: W3 cleanup PR.

### R-15 Residual H-4 — live-read absence

Observable: live Linear/Notion write attempted with no evidenced
target (unknown Graph ID / Step mapping / titles/status/parents;
discovery-external B-1/B-2/B-4): rows created against guesses, wrong
graph updated, or mirrors faked synced while every live read was
BLOCKED needs human-approval.
Control (existing+new): F-A3 — sync never creates; until H-4 resume
condition met, no live tracker writes from worker sessions at all.
New preflight gate: parent records live fields in .planning/
(live-read-<graphId>.md: titles/status/parents/labels, Graph ID, Step
mapping, timestamp); sync refuses unless record exists, GraphID
matches target, fresh, and R-4 optimistic check passes. Otherwise
mirrors report unavailable, never faked.
Fixture tests/test_risk_live_read_gate.py (fake tracker+clock):
(a) no record: refused, create/update counters 0, unavailable.
(b) mismatched GraphID: refused. (c) stale record (fake clock past
freshness bound): refused. (d) matching fresh: update existing row
only (R-2 counters). No case passes on title/branch lookup.
Wave: W4 — the gate for the canary live write. W1-W3 proceed
.planning-only and claim no live state.

### R-16 Residual H-5 — consolidation-map rot

Observable: phase-to-dir map stale — new claimed phase without entry
(or stub dir created), entry pointing at deleted/renamed dir, duplicate
ownership; planning_health then false-fails honest consolidation
(17-19, 22-23, 26-28) or is permanently waived so real drift hides.
Control (existing design+new): H-5A map GENERATED from STATE recorded
consolidation decisions (PR51=16+17, PR52=18, PR53=19, v6 under
phase-21), not hand-maintained; planning_health consumes map instead
of emitting roadmap_phase_without_dir for mapped phases. New:
regeneration-diff check in CI makes rot a red build. Until H-5 answered:
no health-clean claim, no stub dirs.
Fixture tests/test_risk_consolidation_map.py (planning_health
--self-test or unittest): fixture tree+STATE with consolidation record:
generated map equals committed map byte-for-byte. Mutations (drop
phase 18, point 22 at missing dir, duplicate ownership) fail naming
phase+defect. STATE claiming new phase without dir/map fails until
regeneration.
Wave: W5 with checker amendment; no health-clean claim before.

### R-17 Muse capture fabrication — PROTOCOL_FROZEN stays false

Observable: fabricated HAR/fixture or hand-flipped constant marks wire
protocol frozen (transport.ts:22 PROTOCOL_FROZEN=false today) and
phase 27-live reports pass against an unobserved protocol; downstream
builds on invented wire shape/model id (still UNKNOWN by lock).
Control (existing, already pinned): F-A2 never invent captures/freeze;
stays false and 27-live unavailable until real phase-26 freeze (owner
relay+login / HAR drop / X session, discovery-planning s4). Existing
conformance suite already pins this (10/10, discovery-planning s9);
this fixture re-pins at transport surface so a fabrication diff fails
CI even if conformance count changes. Simulated/unavailable reported
as such, never passed.
Fixture: existing conformance tests + tests/test_risk_protocol_frozen.py
(offline): exported PROTOCOL_FROZEN exactly false; live stream reports
unavailable (not pass, not empty-success); planted fake capture fixture
in tempfile tree still yields false/unavailable — fabrication changes
nothing. Constant flip without capture provenance (path+sha256+relay
note) fails review on sight; fixture makes CI say so first.
Wave: pinned now, green every wave. No wave here enables Muse live.

## 3. Master table — risk, control, fixture, wave gate

| ID | Risk | Control | Fixture | Prove before |
|---|---|---|---|---|
| R-1 | Crash windows | persist-before-work, atomic replace, resume-owed + idempotency keys (new) | test_risk_crash_windows.py | W1 a,c; W4 b |
| R-2 | Duplicates | .planning owns; sync updates by GraphID only, never creates | test_risk_duplicates.py | W1 PR; W4 trackers |
| R-3 | Concurrency | CI cancel-in-progress; local scan-refusal; TOCTOU residual open | test_risk_concurrency.py | W1 seq; W3 race or s4 waiver |
| R-4 | Drift overwrite | L2 direction + optimistic snapshot compare (new) | test_risk_drift.py | W4 (local W3) |
| R-5 | Injection bypass | first-token parser + origin provenance (new) | test_risk_injection.py | W1 |
| R-6 | Secret canaries | secrets scan + scrub-before-persist (new) | test_risk_secret_canary.py | W1 |
| R-7 | Flaky CI | frozen foundation steps + determinism rule (new) | test_risk_determinism.py | W1 |
| R-8 | Stale-green SHA | head-bound checks + merge-commit re-verify | test_risk_stale_sha.py | W1 checker; W5 claim |
| R-9 | Unbounded retries | closed TRANSITIONS + per-run caps to blocked (new) | test_risk_retry_caps.py | W1 |
| R-10 | Waived-gate scoring | HITL waiver+(file,rule)+expiry; never compensates | test_risk_waiver_scoring.py | W1; W5 |
| R-11 | Destructive cleanup | narrow errata + diff-first frozen refusal (new) | test_risk_cleanup.py | W3 |
| R-12 | H-1 guardrail bypass | guard entry+_sync_progress, set-difference refusal | test_roadmap_guard.py | W3; F-A1 until |
| R-13 | H-3 log compat | canonical extended shape + tolerant reader | test_selection_log.py | W1 |
| R-14 | H-2 frozen history | R-11 + enumerated-lines diff assertion | test_risk_cleanup.py | W3 |
| R-15 | H-4 live-read absence | F-A3 + recorded-fields preflight (new) | test_risk_live_read_gate.py | W4 |
| R-16 | H-5 map rot | generated map + regeneration-diff CI (new) | test_risk_consolidation_map.py | W5 |
| R-17 | Muse fabrication | PROTOCOL_FROZEN=false pinned, unavailable honesty | conformance + test_risk_protocol_frozen.py | now, every wave |

## 4. Waiver register — nothing waived silently, nothing waived here

This file grants NO waiver. One residual needs a decision before its
gate can pass:
WVR-R3 (candidate, unsigned): n5 s6.4 scan-then-dispatch TOCTOU race.
Closure in order: (1) W3 O_EXCL record creation, R-3 race fixture green
— preferred; (2) human-signed time-boxed waiver naming residual,
affected surface (unattended parallel local dispatch only), expiry
before W4 live enablement, follow-up task. Until one completes the
surface stays disabled (attended sequential only, proven by sequential
fixture). Waiver never extends to tracker writes, roadmap writes, or
quality gates (R-10).
Non-waivable here: R-10 rubric points, R-12 F-A1 hold, R-15 live-read
gate, R-17 PROTOCOL_FROZEN pin — removed only by landing the control
(R-17 only by real phase-26 capture with provenance).
Every other risk has a named fixture; none is fixture-less or relies
on an accepted waiver. Procedural-until-automated items labelled as
such (R-8 post-merge re-verify; n5 s5 zero-new-violation differ) must
not be claimed automated before their differ lands.

## 5. Verification of this file (machine-checkable)

AC-N7-1: grep -c "^| R-" on section 3 = 17 rows R-1..R-17.
AC-N7-2: every section-3 row names control, test fixture (or existing
conformance for R-17), and wave W1..W5; zero fixture-less rows.
AC-N7-3: R-12=H-1, R-14=H-2, R-13=H-3, R-15=H-4, R-16=H-5, R-17=Muse
each appear once as first-class risks, cross-referenced from R-11.
AC-N7-4: section 4 marks no waiver accepted/signed; sole candidate
WVR-R3 names closure paths and expiry bound.

Method: static reads of n2-n5, discovery ledgers (sections cited),
runner.py lines cited. No gates/formatters/suites run (assignment).
gsd-core/ and plugins/ untouched; one file written: this design.
