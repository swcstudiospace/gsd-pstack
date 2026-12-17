# Discovery ledger — skill / subcommand catalog (wave 1)

Scope: 62-tool registry, suite router (`suite_route.py` + TS twin),
dispatch runner mechanics. Method: read-only probes (`jq`, `grep`,
`sha256sum`) over checked-in sources; no gates run. Anything absent
from a source is labelled `UNKNOWN`/`INCOMPLETE`, never guessed.
Hashes: see §7 (no drift vs parent baseline).

## 1. Registry schema — fields present and absent

`tools.json` top level: `programme`, `registry_version`, `tools`
(62). Required per-tool fields `omp-plugin/scripts/tool_registry.py:46-49`:
`name, kind, suite_entry, workflow, subagent, skills, cues,
verification, termination, failure, coverage, entry_point, state_dir`.
Verification keys `tool_registry.py:65-67`: `playbooks, artefacts,
done_check, ww_task`. Entry-point keys `tool_registry.py:79-81`:
`type, ref`.

Zero-hit searches (recorded): `grep -c '"idempotency"' tools.json` → 0;
`grep -c '"inputs"|"outputs"|"preconditions"|"side_effects"'` → 0.
So purpose/preconditions/inputs/outputs/side-effects/idempotency are
**not registry fields**. Below: purpose=`workflow`,
outputs=`verification.*`, failure=`failure` (present 62/62);
inputs/preconditions/idempotency = `INCOMPLETE` unless a script
header supplies them (§4). Completeness (`jq` over 62):
workflow/failure/termination/done_check empty=0; artefacts
non-empty=44 (empty=18); playbooks non-empty=10; ww_task non-null=19;
cues non-empty=26; skills non-empty=32; suite_entry null=38.
`tool_registry.py:182-196`: no verification leg = invalid;
`ww-task` coverage requires `ww_task`.

## 2. Grouping kind × coverage × suite_entry

Kind: gsd=31, task=30, swarm=1 (`quick-fanout`). Coverage:
covered=43, ww-task=13, host-conditional=5, refuse-when-absent=1
(`statechart-verify`). Entry types: code=29, contract=33. All 29
code refs and all 6 distinct contract files exist (§7 rerun).
Suite-linked = 24 tools (23 entries + `workbook-select`→`fallback`,
§5); the other 38 have `suite_entry: null` and are reached only by
explicit name or registry `cues` in the runner.

| kind/cov | suite_entry | n | names |
|---|---|---|---|---|
| gsd/covered | execute-wave, lifecycle, plan-forge, ralph-debug, ralph-milestone, spike-prototype | 6 | same as suite_entry |
| gsd/covered | null | 14 | planning-health, ai-spec-check, capture-queue, graphify-lite, planning-stats, progress-report, nyquist-gap-audit, workflow-forensics, thread-store, handoff-packet, plan-import-check, docs-ingest-inventory, codebase-inventory, milestone-close-check |
| gsd/host-conditional | ui-contract, ui-review-loop | 2 | same |
| gsd/ww-task | audit-sweep, discuss-forge, learn-close, phase-undo, resume-pickup, secure-gate, verify-uat | 7 | same |
| gsd/ww-task | null | 2 | roadmap-crud, uat-test-plan |
| swarm/covered | quick-fanout | 1 | quick-fanout |
| task/covered | ci-ship, code-review-deep, docs-verify, fallback, ralph-exec, review-fix, spec-sharpen | 7 | workbook-select has suite_entry=fallback |
| task/covered | null | 15 | verify-forge, plugin-review, cursor-sdk-scan, harness-drift, cli-agent-lint, pstack-docs-check, new-plugin-pr-check, marketplace-inventory, orchestrate-plan-check, merge-conflict-scan, pr-tidy-check, bench-claim-check, verification-map-check, work-digest, blast-radius-scan |
| task/host-conditional | null | 3 | teamkit-gates, advisor-consult, canvas-packet |
| task/refuse-when-absent | null | 1 | statechart-verify |
| task/ww-task | compat-pass(null), eval-audit, plugin-forge(null), thermo-review(null) | 4 | eval-audit is the only suite-linked one |

Check: 6+14+2+7+2+1+7+15+3+1+4 = 62. Playbook legs (10):
ralph-exec, execute-wave, ci-ship×2, ralph-debug, lifecycle,
plan-forge, workbook-select, spike-prototype, verify-forge,
plugin-review. Empty-artefacts (18): ralph-exec, verify-uat,
execute-wave, ci-ship, ralph-debug, lifecycle, plan-forge,
workbook-select, audit-sweep, secure-gate, eval-audit, phase-undo,
compat-pass, spike-prototype, statechart-verify, verify-forge,
plugin-forge, plugin-review — for these, output leg is a playbook
and/or WW task (19 ww_tasks: verify-uat, audit-sweep, secure-gate,
resume-pickup, learn-close, eval-audit, phase-undo, compat-pass,
ui-contract, ui-review-loop, statechart-verify, plugin-forge,
roadmap-crud, uat-test-plan, discuss-forge, teamkit-gates,
advisor-consult, thermo-review, canvas-packet).

## 3. Per-tool rows (62)

Columns: name | kind/cov/suite | purpose=workflow | entry |
phase-step relevance (from SKILL.md:89-112 suite table +
command-suite.md headings; `xcut`=cross-cutting check, `UNKNOWN`
where no source assigns a phase step). Inputs/preconditions/
side-effects/idempotency: see §1/§4 — `INCOMPLETE` for every row
at registry level; code rows marked `RO` are read-only per script
header (§4), `W` = writes (§4). Failure-mode: registry `failure`
string present 62/62 (full text in tools.json; class in §4 note).

Suite-linked (24) — relevance = the GSD phase step they serve:
- ralph-milestone gsd/cov/ralph-milestone — "GSD milestone lifecycle via ralph_milestone.py" — code:ralph_milestone.py — milestone (all phases) — W
- ralph-exec task/cov/ralph-exec — "one Ralph attempt loop over a single task" — contract#ralph-exec — execute — INCOMPLETE
- verify-uat gsd/ww/verify-uat — "gsd-verify-work / gsd_audit_uat" — contract#verify-uat — verify — INCOMPLETE
- execute-wave gsd/cov/execute-wave — "gsd-execute-phase wave execution" — contract#execute-wave — execute — INCOMPLETE
- ci-ship task/cov/ci-ship — "fix-ci loop into ship" — contract#ci-ship — ship — INCOMPLETE
- quick-fanout swarm/cov/quick-fanout — "gsd-quick with parallel scouts" — contract#quick-fanout — execute (fan-out) — INCOMPLETE
- review-fix task/cov/review-fix — "reviewer findings loop" — contract#review-fix — verify/review — INCOMPLETE
- ralph-debug gsd/cov/ralph-debug — "gsd-debug in a Ralph loop" — contract#ralph-debug — execute/debug — INCOMPLETE
- lifecycle gsd/cov/lifecycle — "GSD lifecycle mapping (discuss/plan/execute/verify/ship…)" — contract#root-lifecycle-mapping — all steps — INCOMPLETE
- plan-forge gsd/cov/plan-forge — "gsd-plan-phase with plan checking" — contract#plan-forge — plan — INCOMPLETE
- workbook-select task/cov/fallback — "poteto-mode workbook selection (the router fallback)" — code:suite_route.py — routing (pre-phase) — W(log)
- audit-sweep gsd/ww/audit-sweep — "gsd-audit-milestone / gsd_audit_fix" — contract#audit-sweep — verify/audit — INCOMPLETE
- secure-gate gsd/ww/secure-gate — "gsd-secure-phase" — contract#secure-gate — verify/security — INCOMPLETE
- docs-verify task/cov/docs-verify — "gsd-docs-update with verification" — contract#docs-verify — verify/docs — INCOMPLETE
- resume-pickup gsd/ww/resume-pickup — "gsd-resume-work / gsd-next" — contract#resume-pickup — lifecycle/resume — INCOMPLETE
- spec-sharpen task/cov/spec-sharpen — "interrogate then spec" — contract#spec-sharpen — discuss/spec — INCOMPLETE
- learn-close gsd/ww/learn-close — "gsd-extract-learnings at close" — contract#learn-close — closeout — INCOMPLETE
- code-review-deep task/cov/code-review-deep — "gsd-code-review at depth" — contract#code-review-deep — verify/review — INCOMPLETE
- eval-audit task/ww/eval-audit — "gsd-eval-review" — contract#eval-audit — verify/eval — INCOMPLETE
- phase-undo gsd/ww/phase-undo — "gsd-undo" — contract#phase-undo — execute/rollback — INCOMPLETE
- spike-prototype gsd/cov/spike-prototype — "gsd-spike" — contract#spike-prototype — pre-execute — INCOMPLETE
- ui-contract gsd/host/ui-contract — "gsd-ui-phase" — contract#ui-contract — plan/UI — INCOMPLETE(host)
- ui-review-loop gsd/host/ui-review-loop — "gsd-ui-review" — contract#ui-review-loop — verify/UI — INCOMPLETE(host)
- discuss-forge gsd/ww/discuss-forge — "gsd-discuss-phase context gathering (HITL / stated-defaults --auto yield)" — contract#discuss-forge — discuss — INCOMPLETE

Null-suite contract tools (9) — purpose from `workflow`:
compat-pass task/ww "check-agent-compatibility skill run" — xcut;
statechart-verify task/refuse "statechart skill run" — verify (refuses without TLC/Lean, `failure` field);
verify-forge task/cov "create-verification-skill … run against a named target" — verify;
plugin-forge task/ww "create-plugin-scaffold run" — xcut;
plugin-review task/cov "review-plugin-submission run" — xcut;
roadmap-crud gsd/ww "gsd-phase ROADMAP.md phase CRUD via roadmap_crud.py" — plan/lifecycle;
uat-test-plan gsd/ww "gsd-add-tests / gsd-validate-phase test planning via uat_test_plan.py" — verify;
teamkit-gates task/host "plugins/cursor-team-kit static gates via teamkit_gates.py" — xcut/host;
advisor-consult task/host "plugins/advisor briefing packet via advisor_packet.py" — discuss/xcut;
thermo-review task/ww "plugins/thermos thermo-nuclear review slot planning via thermo_slots.py" — review;
canvas-packet task/host "pr-review-canvas + docs-canvas packet validation via canvas_packet.py" — xcut/host.
(11 rows listed: 9 named in the probe chunk + roadmap-crud/
uat-test-plan whose entries are command-suite#core-tools;
total contract = 24 suite − workbook-select(code) − ralph-milestone(code) + these 11 = 33. ✓)

Null-suite code tools (27) — all `code:` entries except
ralph-milestone/workbook-select; purpose=workflow (script in §4):
planning-health, ai-spec-check, capture-queue(W), graphify-lite(W),
cursor-sdk-scan, harness-drift, cli-agent-lint, planning-stats,
progress-report, nyquist-gap-audit, workflow-forensics,
thread-store, handoff-packet, plan-import-check,
docs-ingest-inventory, codebase-inventory, milestone-close-check,
pstack-docs-check, new-plugin-pr-check, marketplace-inventory,
orchestrate-plan-check, merge-conflict-scan, pr-tidy-check,
bench-claim-check, verification-map-check, work-digest,
blast-radius-scan. Phase-step relevance: nyquist-gap-audit and
uat-test-plan-adjacent checks = verify; planning-* / roadmap-crud /
progress-report = lifecycle; the rest = xcut (`UNKNOWN` in source —
no per-tool phase assignment). Cues (runner scoring, §5) exist for
26/62 tools, all null-suite code/contract rows except the suite
24 (jq list in §7); suite-linked tools score via router patterns
instead (`runner.py:228-235`).

## 4. Script-derived inputs/outputs/side-effects (code tools)

Headers sampled (`head -n 8..25`): read-only/no-write stated for
planning_health.py:2, ai_spec_check.py:2 ("Never writes anything;
prints one JSON report" :4-6), cursor_sdk_scan.py:2,
planning_stats.py:2, progress_report.py:2, nyquist_gap_audit.py:2,
workflow_forensics.py:2, thread_store.py:5,37, handoff_packet.py:9,
plan_import_check.py:2,74, docs_ingest_inventory.py:2,62,
codebase_inventory.py:2,51, milestone_close_check.py:2,58,
pstack_docs_check.py:2, marketplace_inventory.py:2,
orchestrate_plan_check.py:2, merge_conflict_scan.py:2,
pr_tidy_check.py:2, bench_claim_check.py:2,
verification_map_check.py:2, work_digest.py:2, blast_radius_scan.py:2,
teamkit_gates.py:5-6 ("never edits files"), advisor_packet.py:5-8,
canvas_packet.py:5-9, thermo_slots.py:5-7. Writers: capture_queue.py:2-9
(append-only JSONL, `.gsd/capture-queue/seeds.jsonl`), graphify_lite.py:5-6
(writes `
root/.planning/graphs/graph.json (under the target root)` by default), ralph_milestone.py:5-9 (state machine; state under `.gsd/ralph-milestone/`, artefacts `.gsd/ralph-milestone/state.json`), suite_route.py (append log only when --log given, §5.4). Inputs for the read-only checkers are uniformly a repo/planning tree or caller-supplied JSON fixture (e.g. cli_agent_lint.py:8-12 stdin/--input/--help-file; new_plugin_pr_check.py:5-9 JSON fixture) — per-script flag sets are `INCOMPLETE` here (use `--help`; command-suite.md:1079-1140 lists invocation per script). harness_drift.py:2-12, cli_agent_lint.py:2-12, new_plugin_pr_check.py:2-11 headers state inventory/fixture behaviour without the literal words read-only in the first 8 lines — side-effect for these three is `UNKNOWN` from the sampled header (they are invoked as checkers by `workflow` text; not asserted).
Failure-mode classes (from registry `failure` strings, 62 unique-ish): suite tools mostly "parks with …; never reports unverified work as done" (ralph-exec), "never merges on red" (ci-ship), "never advances a phase on a failed verdict" (ralph-milestone); checkers "reported as findings/findings listed; never rewritten/passed silently"; host tools "recorded as not-run, never as passed" (teamkit-gates class); statechart-verify "refuses when the toolchain is absent; never fabricates a verification result". Full verbatim strings: `jq -r '.tools[]|.name+" :: "+.failure' tools.json`.

## 5. Runner mechanics (runner.py) + suite_route shapes

### 5.1 First-token: host convention, absent in runner code
`omp-plugin/commands/gsd-poteto.md` argument-hint `[
SUBCOMMAND] [PROMPT]…` (line 6) and context (line 36ff): "the first argument may name one of the 28 registered tools" — **stale count, registry is 62** (drift, §7); "An explicit subcommand always wins and dispatches that tool with the rest of the text as its prompt." Same rule `SKILL.md:114`: "naming a registered tool as the first argument dispatches it explicitly", and `SKILL.md:120` (62 tools). Runner itself has **no first-token split**: CLI dispatch takes `--tool` (`runner.py:668`) + `--prompt` (`runner.py:669`); `select_tool` (`runner.py:252-269`) honours explicit only from that flag, else scores the whole prompt text. Absence consequence: if the host passes the first token inside `--prompt` without `--tool`, it is scored as a bare-name cue (+5/+10, §5.3), not treated as explicit — mode stays `autonomous`, and ambiguity/fallback rules still apply. Whether the Omp host actually strips the first token before calling runner.py is `UNKNOWN` from repo sources (no caller code in repo).

### 5.2 Threshold, margin, fallback, exits
- `suite_route.py:418` `CONFIDENCE_THRESHOLD = 2`; TS twin `suite_route.ts:32` same. `route()` returns fallback when best 
score below 2 (`suite_route.py:444-455`); runner mirrors it (`runner.py:278-291`, FALLBACK_TOOL=`workbook-select`, `runner.py:97`, never a scored candidate `runner.py:274`).
- Ambiguity: runner `AMBIGUITY_MARGIN = 1` (`runner.py:96`); a rival scoring ≥threshold within 1 of best **and** materially different (`runner.py:248-250`: different kind OR different subagent) parks the run (`runner.py:295-315`, exit 3, HITL yield object). Pure suite_route has no margin: `route_with_selection` (`suite_route.py:458-537`) marks only an **exact top-score tie** ≥2 as `ambiguous` (entry=None, candidates listed); a 1-point margin wins autonomously there. The two layers therefore disagree on 1-point margins — runner parks, route_with_selection picks. Which layer a given caller uses is `UNKNOWN` from sources.
- Explicit-name layer in route_with_selection: earliest-position bare entry name wins (`suite_route.py:488-500` approx, explicit_hits sorted by match.start) — different from runner `--tool` (always wins regardless of prompt, `runner.py:255-269`).
- Exits: runner `runner.py:90-94` 0 ok / 1 fallback / 2 usage / 3 blocked-parked / 4 complete. suite_route `suite_route.py:33-35`: 0 selected / 1 fallback / 2 usage.

### 5.3 Scoring and double-count
`score_entry` (`suite_route.py:440-441`) sums each compiled pattern's weight once per matching pattern (search, not find-all). Bare entry name pattern (+5) is appended to every entry's compiled list at import (`suite_route.py:431-436` approx; TS identical `suite_route.ts:413-420`). Runner `score_tool` (`runner.py:223-245`) then adds: suite score (incl. that +5) + another +5 when the tool **name** appears (`runner.py:238-240`, regex `(?![\w-])name(?![\w-])` on lowered text) + each registry cue weight (`runner.py:241-244`). **Double-count: a suite-linked tool named bare in the prompt scores +10 from its name alone** (5 via suite_route bare-name pattern + 5 via runner name regex), before any task-shape patterns; estate tools with cues matching their own name can similarly stack. `matched` cues list records both (`suite:`/`name:`/`cue:` prefixes, `runner.py:232-244`).

### 5.4 Log/record schemas — two writers, one file, two shapes
Selection ledger `.gsd/_dispatch/selections.jsonl` (append-only JSONL):
- Runner shape (`runner.py:407-416`, `_append_selection_log` `runner.py:211-217`): `{at, prompt, mode, tool, score, cues_matched[], rivals[], rationale}` (+`run_id` on non-parked dispatch, `runner.py:448`).
- suite_route shape (`suite_route.py:539-577` `append_selection_log`): `{tool, entry, mode, rationale, scores[{entry,score}], ts}` written in that key order.
Both append to the same path with different key sets; no reader in omp-plugin/tests parses either schema (grep `selections.jsonl` hits only writers + tests/test_runner.py:87,106 reading runner lines as text). Canonical schema `UNKNOWN`.
Run records: `.gsd/
TOOL/runs/RUN_ID.json` (`runner.py:186-187`, `run_id` = `run-UTCstamp>-uuid8>` `runner.py:138-140`). Record fields at creation (`runner.py:431-442`): `{run_id, tool, status:"selected", prompt, selection{mode,tool,score,cues_matched,rivals,rationale}, verdict:null, transitions[{seq:1,from:null,to:"selected",at,note}]}`; `record_path` added after first persist (`runner.py:444-447`). Transitions append with seq/at/note and persist before returning the work order (`runner.py:451-…`, docstring `runner.py:56-63`). Verdict-gated `done`: only from `verifying`, needs evidenced pass (`runner.py:44-53` docstring; `validate_verdict`).

## 6. Suite-route shapes vs TS twin — parity method and limits
Entry shape (24 entries, `suite_route.py:57-388` table; TS `suite_route.ts:36-363`): each entry `{entry, shape, workbook, done_check, patterns:[[regex,weight]…]}`; `fallback` has `patterns:[]` (`suite_route.py:379-388`, TS :355-363). Entry order: ralph-exec, ralph-debug, ci-ship, review-fix, plan-forge, spec-sharpen, discuss-forge, execute-wave, verify-uat, audit-sweep, secure-gate, docs-verify, ui-contract, spike-prototype, quick-fanout, learn-close, resume-pickup, ui-review-loop, code-review-deep, phase-undo, eval-audit, ralph-milestone, lifecycle, fallback (`grep '"entry":' suite_route.py` :59-379; TS `entry:` :36-343 same sequence in sampled output).
Parity method (the check, not a rerun): `catalog_lint.py:136-151` `_normalize_table` keeps only `_ENTRY_FIELDS` with patterns coerced to `(str,int)`; Python side parsed with `ast.literal_eval` (`catalog_lint.py:153-171`), TS side with a string-aware scanner decoding TS escapes (`catalog_lint.py:303-329`, header :125-133); diffs emitted per entry/field/pattern and for PRIORITY/threshold (`catalog_lint.py:340-397`, OK line :525). CI wires it at `.github/workflows/ci.yml:99` (`catalog_lint.py --repo .`) plus TS self-test `ci.yml:116-117`.
Limits (evidence-based): parity is **table-level only**. TS grep for `routeWithSelection|explicit|ambiguous|--explain|--log|append` returns **no hits** for the P4 selection API (only `--shape` at `suite_route.ts:11,502,531-563`), whereas Python has `route_with_selection` (`suite_route.py:458`), `append_selection_log` (:539), `--explain/--log` (:616-645). So a passing parity check does **not** imply behavioural/API equivalence; the exact-tie/margin/explicit modes exist only in Python. Behavioural equivalence beyond the 14 shared self-test fixtures (`suite_route.py:581-596`; TS `selfTest` `suite_route.ts:465-…`) is `UNKNOWN` — no differential fuzz in sources found.

## 7. Rerun commands (read-only) + drift vs parent baseline
```bash
jq '.tools|length' omp-plugin/registry/tools.json                                    # 62
jq -r '.tools|group_by(.kind)[]|"\(.[0].kind)=\(length)"' omp-plugin/registry/tools.json
jq -r '.tools[]|select(.entry_point.type=="code")|.entry_point.ref' omp-plugin/registry/tools.json | while read f; do test -f "$f" && echo "OK $f" || echo "MISSING $f"; done
grep -c '"idempotency"' omp-plugin/registry/tools.json                               # 0
grep -n -i 'first.token' omp-plugin/scripts/runner.py                                # no lines
grep -n 'routeWithSelection|--explain|--log' omp-plugin/scripts/suite_route.ts       # no hits (only --shape)
python3 omp-plugin/scripts/suite_route.py --self-test                                # NOT RUN here (skip-gates directive)
python3 omp-plugin/scripts/catalog_lint.py --repo .                                  # NOT RUN here; CI ci.yml:99
node omp-plugin/scripts/suite_route.ts --self-test                                   # NOT RUN here; CI ci.yml:116-117
sha256sum omp-plugin/scripts/suite_route.py omp-plugin/scripts/runner.py omp-plugin/registry/tools.json .planning/STATE.md .planning/ROADMAP.md
```
Hashes at discovery end (parent baseline in parentheses): suite_route.py `ef1d5416df1e…e5b` (=), runner.py `a10cf962cf84…77d` (=), tools.json `3ea0eabe…e96` (=), STATE.md `e4d2b74b…a8a0` (=), ROADMAP.md `47433f56…135123878` (=). **No drift in listed files.** Other files hashed: suite_route.ts `5bd995ed…`, catalog_lint.py `f22c0024…`, ci.yml `be4f8747…`, muse-review.yml `e5ef70ac…`, command-suite.md `5b1011b3…`, SKILL.md `25691403…`, gsd-poteto.md `d2ab32c1…`, tool_registry.py `ac0a8d83…` (full values in discovery transcript; prefixes here). In-source drift found: `commands/gsd-poteto.md` still says "28 registered tools" vs 62 in `SKILL.md:120` and `tools.json` — stale prose, `UNKNOWN` whether intentional.
Cues-bearing tools (26, runner-only scoring): compat-pass, statechart-verify, verify-forge, plugin-forge, plugin-review, planning-health, planning-stats, progress-report, nyquist-gap-audit, workflow-forensics, thread-store, handoff-packet, plan-import-check, docs-ingest-inventory, codebase-inventory, milestone-close-check, pstack-docs-check, new-plugin-pr-check, marketplace-inventory, orchestrate-plan-check, merge-conflict-scan, pr-tidy-check, bench-claim-check, verification-map-check, work-digest, blast-radius-scan.

## 8. UNKNOWN / INCOMPLETE summary
Registry lacks inputs/preconditions/outputs(type)/side-effects/idempotency for all 62 (zero-hits, §1). Contract-tool write sets, host first-token stripping, canonical selections-log schema, runner-vs-route_with_selection layer choice, TS behavioural equivalence beyond fixtures, and per-script flag sets for the 27 code checkers are `UNKNOWN`/`INCOMPLETE` as flagged inline. Nothing above asserts them.