# Design N3 — routing freeze (suite router + runner selection)

Status: **FROZEN. No decisions remain for the coding agent.** Every
`UNKNOWN` in `discovery-skill.md` §5/§8 bearing on routing is
resolved by a named rule below; anything not changed here is frozen
as-is. Evidence: `discovery-skill.md` (62-tool registry,
`suite_route.py`/`runner.py` mechanics, hashes §7),
`discovery-planning.md` (roadmap hazard C-7/U-6),
`tests/test_selection_corpus.py` (frozen cases), and
`omp-plugin/registry/tools.json` (62 rows, cues read this pass).

Locked inputs honoured verbatim: `scoring=rebalance` (cues for all
62 scored tools, every intent cue ≥ 2, single +5 bare-name bonus,
threshold 2), `parser=runner_first_token`,
`corpus=every_tool_positive_negative`, strict HITL on ties.
`gsd-core/` and `plugins/` stay read-only; §10 lists every file the
coding change may touch. House format follows
`.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`:
§11 criteria are Given/When/Then with named verification.

## 1. Matrix columns (normative)

`tool | kind | suite_entry | cues[regex → weight] | bare-name |
threshold | ambiguity | fallback`

- **Candidates**: all 62 registry tools except `workbook-select`
  (fallback target, never a scored candidate — frozen,
  `runner.py:274`).
- **Cue sources do not move**: suite-linked tools (23 scored
  entries) score from `suite_route._ENTRIES` patterns; null-suite
  tools (38) score from registry `cues`. §4 is the normative union.
- **Threshold** `CONFIDENCE_THRESHOLD = 2`
  (`suite_route.py:418`; TS twin `suite_route.ts:32`; runner reads
  it from `suite_route`). Best score under two falls back to
  `workbook-select` (exit 1, mode `fallback`).
- **Ambiguity (runner, authoritative for dispatch)**: a rival
  scoring at least 2 and within `AMBIGUITY_MARGIN = 1` of the best
  score, AND materially different (different `kind` OR different
  `subagent`, `runner.py:248-250` frozen), parks the run: mode
  `parked`, exit 3, HITL yield object, no run record
  (`runner.py:295-315` frozen). Non-material rivals never park.
- **Fallback**: `workbook-select`, mode `fallback`, exit 1,
  recorded in the selections log like any other selection.
- **SuiteRoute divergence frozen, not unified**: pure
  `suite_route.route_with_selection` marks only an exact top-score
  tie at or above 2 as `ambiguous` (1-point margin wins there).
  N3 does not change that library API or its pinned tests
  (`tests/test_selection_log.py` tie case). Dispatch never calls it
  for selection; the runner rule above governs every dispatch.

## 2. Scoring: single +5 bare-name bonus (runner only)

`suite_route.score_entry` and `_COMPILED` (incl. the +5 bare-entry
pattern) are unchanged in Python and TS. All de-duplication happens
in `runner.score_tool` (`runner.py:223-245` rewritten):

1. Extended bare-name test, used for every tool: build the pattern
   by `re.escape`-ing each `-`-separated part of the tool name and
   joining with `[- ]`, bounded by negative lookbehind/ahead for
   word-or-hyphen characters, searched on the lowercased text.
   This matches `ci-ship`, `ci ship`, and `ci-ship:` alike.
2. Suite-linked tool: `score_entry` already adds +5 iff the
   hyphen-only bare pattern matches. The runner adds +5 more ONLY
   when the extended test hits and the hyphen-only pattern
   (recomputed as word-boundary escaped name, case-insensitive)
   does not. Label added by the runner: `name:{tool}`; suite hits
   keep today's `suite:` label. Net name contribution: exactly 5.
3. Null-suite tool: runner adds +5 iff the extended test hits,
   label `name:{tool}`. Registry cue matches are then suppressed
   when the matched text, lowercased with every run of space or
   hyphen collapsed to one hyphen, equals the tool name (the
   name-literal first cue of the §4 weak/strong rows). A match
   whose text differs (e.g. `nyquist`, `benchmark claim check`)
   still scores its cue weight.
4. Everything else in `score_tool` is unchanged: each pattern/cue
   adds its weight once per matching pattern (search, not
   find-all); matched labels keep today's `suite:`/`cue:` forms.

## 3. First-token parser (runner only; no TS twin)

New helper in `runner.py`, consulted by `select_tool` only when
`explicit is None`. Signature/behaviour frozen:

1. `raw = (prompt or "").lstrip()`; empty means no hit.
2. `token_raw` is the first whitespace-delimited field of `raw`
   (`raw.split(None, 1)[0]`). Normalise: drop ONE leading `/` if
   present; lowercase; strip trailing characters in the set
   colon/comma/semicolon, repeatedly (`rstrip(':;,')` semantics).
   No other punctuation is stripped: `ci-ship.` does NOT hit.
3. Hit iff the normalised token is exactly a registry tool name
   (all 62, including `workbook-select`). Case-insensitive exact
   match only: no hyphen/underscore folding (`ci_ship` misses),
   no prefix match (`ci-ships` misses), position zero only (a name
   later in the text never hits here; it scores via §2 instead).
4. On hit: mode is exactly `explicit_first_token`, `score` is
   `null`, `cues_matched` is `["first_token:{name}"]`, `rivals`
   is `[]`, rationale is
   `first token names subcommand {name!r}; explicit first token always wins`.
   It never parks and never falls back, whatever the remainder
   scores. Exit code is `EXIT_OK` (0), including for
   `workbook-select`.
5. Remainder (the effective prompt): text after the first field
   in `raw`, left-stripped; then if it starts with `:`, drop that
   one colon and left-strip again. (`name: rest` and `name : rest`
   both yield `rest`; the colon glued to the token is already
   consumed with the token.) The selection dict always carries
   `effective_prompt`: the remainder on a hit, else the original
   prompt verbatim. `dispatch` records the effective prompt as the
   run record's `prompt`; the selections-log `prompt` field keeps
   the original (see §7).
6. Unknown first token (any non-hit, including name-like tokens):
   NEVER an error. Scoring runs over the FULL original prompt,
   token retained, so it may still earn §2 name/cue score.
   Contrast the unchanged `--tool` flag path: unknown explicit
   still raises `RunnerError` (frozen, `runner.py:255-261`).
7. Precedence: `--tool` flag beats first token beats scoring.
   Flag-present behaviour (mode `explicit`) is byte-unchanged.
8. `suite_route.route_with_selection` explicit detection (bare
   entry name at any position) is unchanged library behaviour and
   is NOT the dispatch parser; hosts no longer strip the token —
   the runner does (rule 5). TS has no equivalent (§9).

## 4. The 62-tool target matrix

Group key: `suite` = §2/§5 patterns (frozen source
`suite_route._ENTRIES`, weights verbatim, plus §5 additions where
marked `+x`); `strong`/`weak`/`new` = registry `cues` groups (§4.2).
Canonical phrase = the corpus positive prompt's load-bearing text
(§6); the coder embeds it in a natural sentence. Every intent cue
weight is at least 2 after this change; the only sub-2 weights left
anywhere are pre-existing suite *supporting* patterns that cannot
select alone (sole instance: `ci-ship` watching-CI = 1, kept).

### 4.1 Suite-linked (24 incl. fallback)

| tool | kind | suite_entry | cues | canonical phrase |
|---|---|---|---|---|
| ralph-milestone | gsd | ralph-milestone | frozen patterns, max 5 | execute all remaining milestone phases autonomously |
| ralph-exec | task | ralph-exec | frozen patterns, max 4 | run this failing phase work unit unattended to completion |
| verify-uat | gsd | verify-uat | frozen patterns, max 4 | verify the built work against the real artifact, UAT |
| execute-wave | gsd | execute-wave | frozen patterns, max 5 | execute the phase build as an ordered execution wave |
| ci-ship | task | ci-ship | frozen patterns, max 5, +x (§5.1) | land this pull request, the checks are passing, merge it to main |
| quick-fanout | swarm | quick-fanout | frozen patterns, max 5 | a small bounded task fanned out to parallel workers |
| review-fix | task | review-fix | frozen patterns, max 5 | fix the review findings and address the feedback |
| ralph-debug | gsd | ralph-debug | frozen patterns, max 5 | root-cause debugging with persistent state |
| lifecycle | gsd | lifecycle | frozen patterns, max 5 | take this project through its lifecycle stages from discuss to verify |
| plan-forge | gsd | plan-forge | frozen patterns, max 5, +x (§5.3) | forge a plan for the new feature: break it into phases with tasks |
| workbook-select | task | fallback | none (fallback, never scored) | make it better |
| audit-sweep | gsd | audit-sweep | frozen patterns, max 5 | run an audit sweep for gaps and unverified items |
| secure-gate | gsd | secure-gate | frozen patterns, max 5, +x (§5.2) | run a security audit of the auth flow, check for vulnerabilities and threats |
| docs-verify | task | docs-verify | frozen patterns, max 4 | verify the documentation matches the code and fix any stale docs |
| resume-pickup | gsd | resume-pickup | frozen patterns, max 5 | resume the run we started yesterday and pick up where we left off |
| spec-sharpen | task | spec-sharpen | frozen patterns, max 5 | sharpen this vague spec into clear requirements |
| learn-close | gsd | learn-close | frozen patterns, max 5 | phase closeout capturing learnings |
| code-review-deep | task | code-review-deep | frozen patterns, max 5 | deep maintainability review of the phase diff |
| eval-audit | task | eval-audit | frozen patterns, max 5 | audit AI phase eval coverage |
| phase-undo | gsd | phase-undo | frozen patterns, max 5 | undo the last phase and roll back its changes |
| spike-prototype | gsd | spike-prototype | frozen patterns, max 5 | build a quick spike prototype to test whether this approach works |
| ui-contract | gsd | ui-contract | frozen patterns, max 5 | UI work needing a design contract before frontend build |
| ui-review-loop | gsd | ui-review-loop | frozen patterns, max 5 | retroactive UI audit of the implemented frontend |
| discuss-forge | gsd | discuss-forge | frozen patterns, max 5 | discuss phase 5 and gather context before planning |

### 4.2 Registry-cue groups (null-suite, 38)

**Strong 6 — keep `cues` byte-verbatim** (only §2 suppression
applies when a name-literal cue matches a bare name):

| tool | kind | cues[regex → w] (verbatim) | canonical phrase |
|---|---|---|---|
| compat-pass | task | `compatib`→3; `interop`→2; `cross[- ]agent`→3 | check compatibility between the two agents and their interop surface |
| statechart-verify | task | `statechart`→4; `state machine`→2; `fsm`→2 | verify the statechart for this state machine with formal methods |
| verify-forge | task | `verification skill`→4; `formal verification`→3 | create a verification skill for formal verification |
| plugin-forge | task | `new plugin`→3; `scaffold.*plugin`→3; `create.*plugin`→2 | scaffold a new plugin for the catalogue |
| plugin-review | task | `review.*plugin`→3; `plugin submission`→4 | review this plugin submission |
| planning-health | gsd | `planning[- ]health`→4; `health check.*planning`→3; `check.*\.planning`→2; `\.planning.*health`→3 | run a planning health check on .planning |

Regexes above abbreviate the leading word-boundary in
`tools.json`; the coder copies the stored regex strings unchanged
for these six rows. All other rows' *existing* cues likewise keep
their stored regex text; only weights/new cues change.

**Weak 20 — raise cue 2 from 1 to 2 (regex unchanged), keep cue 1,
append the NEW cue 3 shown (full regex, weight as written).** All
20 get a cue 3; there is no per-tool discretion left.

| tool | cue1 (kept) | cue2 raised →2 | NEW cue3 | canonical phrase |
|---|---|---|---|---|
| planning-stats | name→2 | `gsd[- ]stats`→2 | `\b(planning\|phase) (counts?\|totals\|metrics)\b`→2 | show the phase counts |
| progress-report | name→2 | `gsd[- ]progress`→2 | `\bwhere are we\b`→2 | where are we on this phase |
| nyquist-gap-audit | `nyquist`→2 | `gap[- ]audit`→2 | `\bvalidation gaps?\b`→2 | find the validation gaps |
| workflow-forensics | name→2 | `forensics`→2 | `\bworkflow\b.*\bpost[- ]mortem\b`→2 | workflow post-mortem |
| thread-store | name→2 | `\.planning/threads`→2 | `\b(resume\|park) (the )?thread\b`→2 | resume the thread |
| handoff-packet | name→2 | `pause[- ]work`→2 | `\bhand (this\|it) off\b`→2 | hand this off to the next agent |
| plan-import-check | name→2 | `import[- ]check.*plan`→2 | `\bimport(ing)?\b.*\b(external\|outside) plan\b`→2 | import an external plan |

Table-writing note (applies to §4.2/§4.3 below): a pipe inside a
regex is escaped for markdown as `\|`; the JSON string the coder
writes uses the bare `|` alternation character.

| tool | cue1 (kept) | cue2 raised →2 | NEW cue3 | canonical phrase |
|---|---|---|---|---|
| docs-ingest-inventory | name→2 | `ingest[- ]docs`→2 | `\bingest\b.*\binventory\b`→4 | ingest and inventory the external docs |
| codebase-inventory | name→2 | `map[- ]codebase`→2 | `\binventory (the\|this) codebase\b`→2 | inventory the codebase |
| milestone-close-check | name→2 | `complete[- ]milestone`→2 | `\bclos(e\|ing) (out )?(the )?milestone\b`→2 | close out the milestone |
| pstack-docs-check | name→2 | `check[- ]pstack[- ]docs`→2 | `\bpstack docs?\b.*\bchecks?\b`→3 | pstack docs check |
| new-plugin-pr-check | name→2 | `check[- ]new[- ]plugin[- ]pr`→2 | `\bnew[- ]plugin[- ]pr (checks?\|gate\|lint)\b`→2 | run the new-plugin PR gate |
| marketplace-inventory | name→2 | `validate[- ]plugins`→2 | `\b(list\|inventory) (the )?marketplace\b`→2 | list the marketplace |
| orchestrate-plan-check | name→2 | `orchestrate[- ]adapter[- ]contract`→2 | `\bcheck (the )?orchestrator'?s plan\b`→2 | check the orchestrator's plan |
| merge-conflict-scan | name→2 | `fix[- ]merge[- ]conflicts`→2 | `\bfind\b.*\bmerge conflicts?\b`→2 | find the merge conflicts |
| pr-tidy-check | name→2 | `make[- ]pr[- ]easy[- ]to[- ]review`→2 | `\btidy (up )?the (pr\|pull request)\b`→2 | tidy up the pull request |
| bench-claim-check | `bench...claim[- ]check`→2 | `benchmark[- ]checklist`→2 | `\bverify (the )?bench(mark)? claim\b`→2 | verify the benchmark claim |
| verification-map-check | name→2 | `verification[- ]map`→2 | `\btrace\b.*\b(requirements?\|criteria)\b.*\btests?\b`→2 | trace every requirement to a test |
| work-digest | name→2 | `what[- ]did[- ]i[- ]get[- ]done`→2 | `\bsummar(ize\|y) (my\|today's\|this week's) work\b`→2 | summarize my work |
| blast-radius-scan | name→2 | `blast[- ]radius`→2 | `\bwhat breaks\b.*\b(this\|the) change\b`→2 | what breaks with this change |

Weight notes (frozen, do not renormalise): `docs-ingest` cue3 = 4
must clear `docs-verify`'s bare-`docs` pattern (2) by the margin;
`pstack-docs` cue3 = 3 with a `pstack docs … check` word order that
`docs-verify`'s `verify…docs` pattern cannot match. Known retained
limitation: `milestone-close` cue2 `complete[- ]milestone` needs
the contiguous phrase; `complete the milestone` misses it and
relies on cue3 — accepted, regex kept verbatim.

### 4.3 Cue-less 12 — two NEW intent cues each (weight as written)

| tool | kind | NEW cue1 | NEW cue2 | canonical phrase |
|---|---|---|---|---|
| roadmap-crud | gsd | `\b(add\|insert\|remove\|rename)\b.*\bphase\b.*\broadmap\b`→3 | `\broadmap phases?\b`→2 | list the roadmap phases |
| uat-test-plan | gsd | `\badd tests\b`→2 | `\btest plan\b`→2 | write a test plan for phase 3 |
| ai-spec-check | gsd | `\bai[- ]spec\b`→3 | `\bai[- ]spec contract\b`→2 | validate the AI-SPEC contract |
| capture-queue | gsd | `\bcapture (a\|the\|this) (idea\|seed\|backlog item)\b`→3 | `\b(backlog\|seed) queue\b`→2 | capture this idea |
| graphify-lite | gsd | `\bgraphify\b`→3 | `\b(import\|dependency\|code) graph\b`→2 | build the import graph |
| cursor-sdk-scan | task | `\bcursor[- ]sdk\b`→3 | `\bscan\b.*\bcursor\b`→2 | scan the Cursor SDK surface |

Hazard (frozen): `roadmap-crud` cue1 names write intents, but this
repo's ROADMAP triggers the `discovery-planning.md` C-7 hazard
(`roadmap_crud.py` max phase 15; `_sync_progress` writes would
delete Progress 16–28). Selection is not execution: the corpus
positive uses the read-only cue2 phrase above, N3 does not touch
`roadmap_crud.py`, and no N3 test may invoke it or
`_sync_progress` on this repo. Fixing the parser model is a
separate, already-known work item, not a routing decision.

| tool | kind | NEW cue1 | NEW cue2 | canonical phrase |
|---|---|---|---|---|
| harness-drift | task | `\bharness drift\b`→3 | `\bmirror drift\b`→2 | check mirror drift |
| cli-agent-lint | task | `\bcli shape\b.*\blint\b`→3 | `\blint\b.*\b(help\|usage) text\b`→2 | check the CLI shape lint |
| teamkit-gates | task | `\bteamkit\b.*\bgates?\b`→3 | `\bcursor[- ]team[- ]kit\b`→2 | run the teamkit gates |
| advisor-consult | task | `\badvisor briefing\b`→3 | `\badvisor\b.*\bpacket\b`→2 | prepare an advisor packet |
| thermo-review | task | `\bthermo slots?\b`→3 | `\bthermo\b.*\bslot planning\b`→2 | thermo slot planning |
| canvas-packet | task | `\b(pr[- ]review[- ]canvas\|docs[- ]canvas\|canvas)\b.*\bpacket\b`→3 | `\bpacket validation\b`→2 | validate the PR review canvas packet |

Notes (frozen): `thermo-review` cues are deliberately slot-based;
the phrase `thermo-nuclear` stays owned by `code-review-deep`
(its weight-5 pattern) — see negative N-thermo in §6.
`harness-drift` cue1 is name-literal in space form, so §2.3
suppresses it in favour of the +5 name bonus; its canonical
phrase uses cue2 only. Count check: 24 suite + 6 strong + 20 weak
+ 12 new = 62 rows, every scored tool with at least one intent
cue at weight ≥ 2 callable in a natural phrase.

## 5. Xfail promotions (pattern additions, py + ts identical)

Additions only — no existing pattern is edited, removed, or
reweighted. Each addition is appended to the named entry's
`patterns` list in BOTH `suite_route.py` (`_ENTRIES`) and
`suite_route.ts` (same entry, same regex string, same weight), so
`catalog_lint.py` parity holds unchanged. Promotion mechanics for
all three: move the case from `XFAIL_CASES` to `SINGLE_TASK_CASES`
in `tests/test_selection_corpus.py` in the same change (the
sequencing guard in §8 then passes on the emptied entries).

### 5.1 `ship_synonym_land_pr` → `ci-ship` (append to `ci-ship`)

- `\b(land|merge|ship)\b.*\b(pull request|to main|into main)\b` → 4
- `\bpull request\b.*\bchecks? (are )?(passing|green)\b` → 3

Score check on the frozen prompt ("land this pull request, the
checks are passing, merge it to main"): existing `ci-ship`
patterns score 0 (no `pr`/`stack`/`branch` token, no `ci` token);
addition 1 matches twice but counts once = 4, addition 2 = 3,
total 7, no rival at threshold. Programme-brief safety: the brief
contains neither `pull request` nor contiguous `to main`
("to the Main branch"), so its recorded score-3 mis-selection is
byte-unchanged and that case stays xfail (§8).

### 5.2 `security_audit` → `secure-gate` (append to `secure-gate`)

- `\bsecurity audit\b` → 4
- `\b(security|auth)\b.*\b(vulnerabilit\w*|threats?)\b` → 3

Score check ("run a security audit of the auth flow, check for
vulnerabilities and threats"): existing `secure-gate` patterns
score 0 (no `gate`, no `secure-phase`, no `threat mitigation`);
additions score 4 + 3 = 7. Nearest rival `audit-sweep` scores 0
(no `audit sweep`, no gaps/unverified/outstanding wording).

### 5.3 `forge_plan` → `plan-forge` (append to `plan-forge`)

- `\bforge\b.*\bplan\b` → 4
- `\bbreak\b.*\b(phases|tasks)\b` → 3

Score check ("forge a plan for the new feature: break it into
phases with tasks"): existing `plan-forge` patterns score 0
(no `verifiable plan`, no `plan-phase`, no `before build`, no
`create … plan for phase`); additions score 4 + 3 = 7. Nearest
rivals score 0 (`roadmap-crud` needs a roadmap token;
`execute-wave` needs a wave token).

Non-goal (frozen): the `TestProgrammeShape` xfail (programme brief
must park, today selects `ci-ship` at 3) is NOT promoted by N3.
§5.1 is specifically worded to leave it byte-unchanged; parking
multi-intent programme briefs needs a separate scorer decision
and its own guard-promotion PR.

## 6. Corpus standard (`tests/test_selection_corpus.py`)

### 6.1 Positives: exactly 62, one per tool

New `POSITIVE_CASES = [(case_id, prompt, mode, tool), …]` plus a
`CANONICAL_PHRASES` dict copied verbatim from the §4 tables.
Rules, all enforced by a new `TestCorpusCoverage` meta-test:

1. `{tool for … in POSITIVE_CASES}` equals the 62 registry names
   exactly (no duplicates, none missing).
2. Each prompt contains its tool's canonical phrase as a
   case-insensitive substring (the coder may embed the phrase in a
   fuller natural sentence; the phrase itself is not editable).
3. `workbook-select`'s positive is the sole exception to
   autonomous selection: mode `fallback`, tool `workbook-select`,
   prompt `make it better`. The other 61 positives assert mode
   `autonomous` via the existing `check_route` helper.
4. Margin recorded, not eyeballed: for each autonomous positive
   the test recomputes scores with `runner.score_tool` over the
   live registry and asserts (a) winner score ≥ 2, (b) winner
   minus best materially-different rival score ≥ 2. A positive
   that wins by 0–1 over a material rival is a design defect to
   fix in the phrase/cue, never by lowering this bar.

### 6.2 Negatives: must-NOT-select cases (`NEGATIVE_CASES`)

Same tuple shape/assertion as positives (exact mode + tool, not a
mere inequality). Every tool *class* (kind) has a below-threshold
negative, plus lure negatives where a rival's vocabulary must not
win. Designed outcomes:

| id | prompt | designed mode → tool |
|---|---|---|
| neg-fallback-gsd | phase stuff, planning things | fallback → workbook-select |
| neg-fallback-task | fix stuff and check things | fallback → workbook-select |
| neg-fallback-swarm | quickly do a small thing | fallback → workbook-select |
| neg-thermo-lure | thermo-nuclear deep code review | autonomous → code-review-deep (not thermo-review) |
| neg-graphify-lure | map-codebase the repo | autonomous → codebase-inventory (not graphify-lite) |
| neg-aispec-lure | check the AI-SPEC | parked → None (ai-spec-check 3 ties eval-audit 3, kinds differ) |
| neg-plugin-lure | scaffold a new plugin | autonomous → plugin-forge (not plugin-review) |
| neg-roadmap-lure | create a plan for phase 2 before build | autonomous → plan-forge (not roadmap-crud) |

### 6.3 Parked: designed material-difference ties (≥ 3 new + 1 existing)

New `PARKED_CASES` asserted via existing `check_parked` (exit 3,
mode `parked`, no run record). Arithmetic uses §4 weights:

| id | prompt | scores (material difference) |
|---|---|---|
| park-plugin-pair (existing) | review this plugin submission and scaffold a new plugin like it | plugin-review 7 vs plugin-forge 6, subagents differ |
| park-compat-health | check agent compatibility and planning health | compat-pass 3 vs planning-health 4, kind differs |
| park-stats-digest | show gsd stats and tell me what did i get done | planning-stats 2 vs work-digest 2, kind differs |
| park-statechart-health | state machine formal methods for .planning health | statechart-verify 2 vs planning-health 3, kind differs |

### 6.4 First-token corpus cases (`FIRST_TOKEN_CASES`)

Dispatch-level, through `runner.dispatch`; each asserts mode, tool,
exit code, and `selection["effective_prompt"]` (§3 rule 5):

| id | prompt | mode → tool | effective_prompt |
|---|---|---|---|
| ft-hit | ci-ship land this pull request | explicit_first_token → ci-ship | land this pull request |
| ft-hit-colon | plan-forge: forge a plan for phase 2 | explicit_first_token → plan-forge | forge a plan for phase 2 |
| ft-hit-slash | /secure-gate run a security audit | explicit_first_token → secure-gate | run a security audit |
| ft-hit-case | RALPH-DEBUG debug this crash | explicit_first_token → ralph-debug | debug this crash |
| ft-workbook | workbook-select pick a workbook | explicit_first_token → workbook-select (exit 0, not fallback 1) | pick a workbook |
| ft-unknown-name | ci-ships land the pr | autonomous → ci-ship (land…pr pattern 3; no name bonus, no first-token) | (original prompt) |
| ft-unknown-word | frobnicate the widget | fallback → workbook-select | (original prompt) |
| ft-not-first | please run ci-ship now | autonomous → ci-ship (single +5 name, §2) | (original prompt) |
| ft-underscore | ci_ship land the pr | autonomous → ci-ship (land…pr pattern 3; underscore not folded) | (original prompt) |

## 7. Selections log: single writer, schema v2, backward reads

Today two writers append different shapes to
`.gsd/_dispatch/selections.jsonl` (runner shape `runner.py:407-416`,
suite shape `suite_route.py:539-577`; discovery-skill §5.4).
Frozen resolution:

- **Sole writer**: `suite_route.append_selection_log(path, record,
  now=None)` — the lower layer both callers already have (runner
  imports `suite_route`; the reverse would cycle). `runner.py`
  DELETES `_append_selection_log` (`runner.py:211-217`) and calls
  the suite writer with the `assert_state_path`-resolved
  destination, exactly as it resolves the path today. The
  `suite_route` CLI `--log` path is unchanged in kind.
- **Schema v2** — the writer emits exactly these keys, in this
  order, one JSON object per line:

  `schema_version` (int, always 2) · `ts` (number, from `now`:
  numeric value as-is, callable result, or `time.time()` when
  `None`) · `at` (ISO-8601 `…Z` string derived from `ts`, second
  precision — preserves the runner's old `at` field and keeps
  fixed-`now` output byte-identical) · `tool` (string or null) ·
  `entry` (string or null; suite entry, or the tool's
  `suite_entry`, or `fallback`) · `mode` · `prompt` (original
  prompt; `""` when the caller supplies none, e.g. suite CLI) ·
  `effective_prompt` (string on `explicit_first_token`, else
  null) · `score` (int or null) · `cues_matched` (list of str,
  default `[]`) · `rivals` (list of `{tool, score, cues_matched}`,
  default `[]`) · `scores` (list of `{entry, score}`, default
  `[]`) · `rationale` (string, default `""`) · `run_id` (string
  or null; null for parked and suite-CLI lines).
- **Writer input mapping** (frozen): `tool` = record `tool` or
  `entry`; `entry` = record `entry` (may be null on ambiguous/
  parked); `scores`/`rivals` items are re-emitted as plain
  `{entry, score}` / `{tool, score, cues_matched}` dicts in that
  key order. Non-dict records and non-dict `scores`/`rivals` items
  still raise `TypeError` before any byte is written (frozen
  behaviour, extended to `rivals`). The runner passes its current
  `log_entry` fields plus `entry` and `run_id`; it passes
  `now=None` (real clock) — its old client-side `at` is no longer
  computed for the log line.
- **Backward-read compat**: new `suite_route.read_selection_log(path)`
  returns canonical v2 dicts. A line without `schema_version` is
  v1 and is normalised, never guessed at: runner-v1 lines
  (`at,prompt,mode,tool,score,cues_matched,rivals,rationale`,
  optional `run_id`) gain `schema_version=1, ts=None, entry=None,
  effective_prompt=None, scores=[]`; suite-v1 lines
  (`tool,entry,mode,rationale,scores,ts`) gain
  `schema_version=1, at=None, prompt="", effective_prompt=None,
  score=None, cues_matched=[], rivals=[], run_id=None`. v2 lines
  pass through with all 14 keys. Blank lines are skipped.
- **Run records**: only the prompt source changes — on
  `explicit_first_token` the run record's `prompt` is the
  effective prompt (§3.5); the nested `selection` object gains
  the `effective_prompt` key alongside today's six keys. Parked
  dispatches still write no run record.

## 8. Regression guard: the frozen 22 designed routes

All 22 stay green (strict, or xfail where marked) with NO
re-baselining of any designed outcome. The coder must not edit a
prompt, mode, or tool below; a failure here means the scorer
change is wrong, not the case.

| cases (ids) | designed | post-N3 reason |
|---|---|---|
| ship_green_pr | autonomous ci-ship | unchanged: existing patterns score 6; §5.1 additions do not match (no `pull request`/`to main`) |
| debug_crash | autonomous ralph-debug | unchanged: no §4/§5 cue matches |
| run_milestone | autonomous ralph-milestone | unchanged: `run … milestone … all phases` pattern 4 |
| verify_docs | autonomous docs-verify | unchanged: no new cue matches (`pstack docs check` wording absent) |
| compat_check | autonomous compat-pass | unchanged: strong cues verbatim; no new cue matches |
| statechart_check | autonomous statechart-verify | unchanged: `formal methods` does not match verify-forge `formal verification` |
| scaffold_plugin | autonomous plugin-forge | unchanged: strong cues verbatim; new-plugin-pr cues need pr/gate tokens |
| review_feedback_fix | autonomous review-fix | unchanged: plugin-review needs a `plugin` token, absent |
| uat_signoff | autonomous verify-uat | unchanged: uat-test-plan cues need `test plan`/`add tests`, absent |
| execute_wave | autonomous execute-wave | unchanged: no §4/§5 cue matches |
| full_lifecycle | autonomous lifecycle | unchanged via single +5: bare `lifecycle` in suite pattern only (§2.2 runner adds 0) |
| undo_phase | autonomous phase-undo | unchanged: no §4/§5 cue matches |
| spike_prototype | autonomous spike-prototype | unchanged: no §4/§5 cue matches |
| sharpen_spec | autonomous spec-sharpen | unchanged: `sharpen…spec` pattern 4 |
| resume_yesterday, resume_previous_session | autonomous resume-pickup | unchanged: no §4/§5 cue matches either prompt |
| ship_synonym_land_pr | autonomous ci-ship | PROMOTED (§5.1, score 7); move XFAIL→SINGLE |
| security_audit | autonomous secure-gate | PROMOTED (§5.2, score 7); move XFAIL→SINGLE |
| forge_plan | autonomous plan-forge | PROMOTED (§5.3, score 7); move XFAIL→SINGLE |
| programme_brief (TestProgrammeShape) | parked (designed) | stays xfail: §5.1 wording leaves brief selecting ci-ship at 3; guard subtest still passes |
| plugin_review_vs_forge_parks | parked, exit 3 | unchanged: 7 vs 6 within margin 1, subagents differ |
| underspecified_falls_back | fallback workbook-select | unchanged: no §4 cue matches `make it better` |

Invariant tests around the 22 (also frozen): `TestXfailSequencingGuard`
(2 tests — after promotion `XFAIL_CASES` is empty, markers match,
programme subtest still asserts the brief does not yet park) and
`TestExplicitShape` (3 tests — flag path unchanged; the
`{target}: {brief}` prompt still resolves `explicit` because the
flag/helper precedence in §3.7 puts `--tool` first, and
`route_with_selection` detection is untouched).

Re-baselined tests OUTSIDE the frozen 22 — the only test edits
allowed beyond §6 additions: (a) `tests/test_selection_log.py`
key-order assertion becomes the §7 v2 list, plus `ts`/`at`
assertions under the fixed clock; (b) `runner.py --self-test`
synthetic prompts (`please alpha fix this`, `alpha fix …`) still
pass because first tokens `please`/`alpha` are not synthetic tool
names (`alpha-fix` is) — no edit needed, verify by running it.
(c) `tests/test_suite_route.py` needs no edit: no pattern-count
or weight assertions exist on the three amended entries.

## 9. Exact files to change

| file | change |
|---|---|
| `omp-plugin/registry/tools.json` | §4.2 weak-20 cue2 weights 1→2 + cue3 appends; §4.3 cue-less-12 cue appends. Strong-6 and suite-24 rows untouched. `registry_version` NOT bumped (data change, schema unchanged; `tool_registry.py` validation already accepts `[regex, int≥1]` cues) |
| `omp-plugin/scripts/suite_route.py` | §5 six pattern appends (3 entries); §7 `append_selection_log` v2 + new `read_selection_log`. `_ENTRIES` weights, `_COMPILED`, `route`, `route_with_selection`, exits otherwise unchanged |
| `omp-plugin/scripts/suite_route.ts` | §5 six pattern appends ONLY (identical regex strings + weights, same entries). No `routeWithSelection`, no `--explain`/`--log`, no first-token, no name-bonus change: TS behavioural parity beyond the pattern table remains exactly as today (discovery-skill §5.5) and is not claimed by N3 |
| `omp-plugin/scripts/runner.py` | §2 `score_tool` rewrite; §3 first-token helper + `select_tool`/`dispatch` wiring (effective prompt, §7 run-record keys); §7 delete `_append_selection_log`, delegate to `suite_route.append_selection_log`. **No TS twin exists for runner.py — none is created** |
| `tests/test_selection_corpus.py` | §5 promotions; §6 `POSITIVE_CASES`+`CANONICAL_PHRASES`+`TestCorpusCoverage`, `NEGATIVE_CASES`, `PARKED_CASES`, `FIRST_TOKEN_CASES` |
| `tests/test_runner.py` | first-token unit tests (precedence incl. flag-beats-token, unknown-flag still raises) + §2 regression: bare `ci-ship` prompt contributes exactly 5 name points via `score_tool` |
| `tests/test_selection_log.py` | §7 v2 key order + fixed-clock `ts`/`at`; `read_selection_log` v1-runner/v1-suite/v2/blank-line tests |

Explicitly NOT touched: `catalog_lint.py` (parity reads both
tables generically), `tool_registry.py`, `roadmap_crud.py` (§4.3
hazard), `tests/test_suite_route.py`, `.planning/ROADMAP.md`,
`.planning/STATE.md`, `gsd-core/`, `plugins/`.

## 10. Acceptance criteria (machine-checkable)

- **AC-N3-MATRIX-1** Given `tools.json` after the change, when its
  62 rows are parsed, then every scored tool (≠ workbook-select)
  has at least two intent cues of weight ≥ 2 in its §4 source
  (registry `cues` for null-suite; `_ENTRIES` patterns for suite,
  sole sub-2 exception `ci-ship` watching = 1), and the 20 weak
  rows show cue2 = 2 plus the §4 cue3. Verification: registry
  parse assertion in `TestCorpusCoverage`; `grep` on the diff.
- **AC-N3-NAME-1** Given prompt `ci-ship`, when
  `runner.score_tool` scores the `ci-ship` tool, then the name
  contributes exactly 5 (not 10), and a space-form bare name
  (`ci ship`) also contributes exactly 5. Verification:
  `tests/test_runner.py` new test; `runner.py --self-test` exit 0.
- **AC-N3-FT-1** Given the §6.4 prompts, when dispatched, then
  mode/tool/exit/effective_prompt match the table exactly;
  unknown first tokens never raise and score over the full
  prompt. Verification: `FIRST_TOKEN_CASES` in
  `tests/test_selection_corpus.py` + `tests/test_runner.py`
  precedence tests.
- **AC-N3-XFAIL-1** Given the three §5 prompts, when dispatched,
  then each selects its designed tool autonomously at score 7,
  and none remains in `XFAIL_CASES`. Verification:
  `python3 -m unittest discover -s tests -p test_selection_corpus.py`
  exit 0 with the sequencing guard green.
- **AC-N3-CORPUS-1** Given the corpus after the change, when
  `TestCorpusCoverage` runs, then positives cover exactly the 62
  registry names, every prompt contains its §4 canonical phrase,
  the 61 autonomous positives win by margin ≥ 2 over the best
  materially-different rival, and workbook-select falls back.
  Verification: `python3 -m unittest discover -s tests -p test_selection_corpus.py` exit 0.
- **AC-N3-CORPUS-2** Given `NEGATIVE_CASES`/`PARKED_CASES`, when
  dispatched, then each designed mode/tool in §6.2/§6.3 is
  observed exactly, parked cases exit 3 with no run record.
  Verification: same module run, exit 0.
- **AC-N3-LOG-1** Given a fixed-`now` append and a mixed v1/v2
  file, when written/read back, then lines are byte-identical
  under the fixed clock with the 14-key v2 order, and
  `read_selection_log` normalises both v1 shapes per §7;
  `runner._append_selection_log` no longer exists.
  Verification: `tests/test_selection_log.py` exit 0; `grep`
  assertion over `runner.py`.
- **AC-N3-PARITY-1** Given the amended tables, when
  `python3 omp-plugin/scripts/catalog_lint.py --repo .` and the
  TS self-test run, then both exit 0 and no TS file other than
  the six pattern appends changed. Verification: CI commands
  `ci.yml:99,116-117` exit codes; diff file list = §9.
- **AC-N3-REGRESS-1** Given the frozen 22, when the corpus runs,
  then every §8 outcome is observed unchanged (promotions now
  strict, programme brief still the sole routing xfail).
  Verification: `python3 -m unittest discover -s tests -p test_selection_corpus.py` exit 0, zero
  unexpected successes.
- **AC-N3-HAZARD-1** Given the change, when the diff is listed,
  then `roadmap_crud.py`, `.planning/ROADMAP.md`, and
  `.planning/STATE.md` are untouched and no test invokes them
  for execution. Verification: file-list grep over the diff.

## 11. Discovery UNKNOWNs resolved; non-goals

Resolved by this freeze (discovery-skill §5/§8): host first-token
stripping → runner-owned §3; canonical selections-log schema →
§7 v2 single writer; runner-vs-`route_with_selection` layer
choice → runner authoritative for dispatch, suite API frozen
(§1); TS equivalence → pattern-table parity only, behavioural
equivalence explicitly not claimed (§9). Registry
inputs/preconditions/idempotency absence is unchanged and out of
scope: routing needs only name/kind/subagent/suite_entry/cues.

Non-goals (any coder temptation to the contrary is a defect):
promoting the programme-brief xfail (§5.3 note); unifying the
margin-1 and exact-tie layers (§1); moving cues between registry
and `_ENTRIES` (§1); adding a TS runner or TS selection API (§9);
fixing `roadmap_crud.py` or the stale `28 registered tools` prose
in `commands/gsd-poteto.md` (§4.3 hazard) — that last line is
recorded here as known drift from discovery-skill §7 for a docs
change, not silently corrected inside N3.
