# Design freeze n6 — sync projection, persisted HITL gate, merge gate evaluator

Status: **FROZEN design** (waves 3–4, graph n6). Implementation is a later
coding wave; this file changes no product file. `gsd-core/` and `plugins/`
are read-only. No gates, formatters, or test suites were run (assignment:
skip gates). Every load-bearing claim cites a file read in wave 1–2
discovery or the sibling freezes in this directory:
`discovery-{planning,external,ci-quality,skill,workbooks}.md`,
`design-n2-ambiguities.md` (H-1…H-5), `design-n5-loop-gates.md`.

Locked inputs (not re-decided): `canary_then_remaining`;
`planning_via_notion` (`.planning` owns identity/status, Notion mirrors,
Linear derived, no bidirectional writes); adopt-absolute 5/5 rubric;
ONE workbook/step strict HITL ties; `rebalance`; `legs_plus_entries`;
`first-token`; `full-corpus`. Proven estate, frozen as-is: runner
single-writer `.gsd` state + verdict gates (`runner.py:30-56` per design
n5 §1); squash merges in practice since PR #20
(`discovery-ci-quality.md` §4); required checks `foundation` +
`Ultrathink Muse Review` on `main` (`discovery-ci-quality.md` §2);
5/5 armed auto-merge is the de-facto merge executor
(`.github/workflows/muse-review.yml:321-325,351`); ultrathink-sync
updates existing rows only, found by Graph ID
(`discovery-external.md` §2–§3).

## 0. Assumed H-defaults (pending owner HITL this turn) and deviations

Design assumes the n2 recommendations, per the wave brief. Any owner
answer differing from a default below reopens only the section named.

| Packet | Assumed default | Binds here | Deviation flag |
|---|---|---|---|
| H-1 | Hybrid guardrail (n5 §3 `raw_max` vs `parsed_max` refusal; hand-edit ROADMAP until parser fix lands with tests) | §2.1 reader must use the same raw scan | None taken |
| H-2 | Narrow errata cleanup (live-status lines + dangling ref only; frozen decision text untouched + errata note) | §2.4 status derivation reads cleaned live lines; until cleanup lands, stale "pending merge" lines are a known input defect, reported, never silently corrected by sync | None taken |
| H-3 | Canonical runner shape + tolerant reader for `selections.jsonl` | §3 records copy the parked selection payload verbatim at park time and never re-parse the log later, so n6 is H-3-independent: either H-3 answer leaves §3 unchanged | None taken; independence is deliberate, not a deviation |
| H-4 | `.planning`-only for coding; parent live-read gate before first live write (`design-n2-ambiguities.md` H-4 option C + A-as-gate) | §2.9, §6: every live-write capability default-off until the recorded H-4 resume exists | None taken |
| H-5 | Checker consolidation map (phase → owning dir recorded in `.planning/`, generated from STATE decisions) | §2.3 `planning_dir` is sourced from that map once it lands; until then the reader records `planning_dir: null` and never guesses a dir | One sequencing note, not a deviation: sync-map must not become a second hand-maintained consolidation map — it references the H-5 map's phase→dir result, it does not re-decide it |

## 1. Direction and authority (frozen)

1. **One-way projection:** `.planning/` (committed) → Notion mirror →
   Linear derived. Never reverse, never Linear-first. Historical
   Linear-wins decision 8 (`STATE.md:86-88`) is superseded by decision 21
   (`.planning` wins over mirrors, `STATE.md:262-268`) and the current
   lock; live writes sequenced Linear-first are forbidden (n2 F-A7,
   EXT-B3).
2. **`.planning` is the only status truth.** Runner state under `.gsd/`
   is execution evidence, never lifecycle truth: runner `done` ⇏ phase
   complete (n5 §1 mapping). The sync reader (§2.1) reads committed
   `.planning/` files only; it must not derive status from
   `.gsd/*/runs/*.json`.
3. **Sync never creates.** Row/issue creation is kickoff's job only
   (ultrathink-sync precedent, `discovery-external.md` §2; n2 F-A3).
   Sync updates existing targets found by natural key, or reports.
4. **No live transport in repo code.** No `LINEAR_*`/`NOTION_*`
   credentials exist in worker env; access is host MCP OAuth at the
   parent session (EXT-B5). The one new helper (§5) is pure: it computes
   projections, digests, and verdicts from files/JSON inputs. Live
   reads/writes are performed by the parent session via MCP executing
   the helper's payloads — see §2.9 gating. This is the smallest-change
   reading of EXT-B5, not a missing feature.

## 2. Sync projection

### 2.1 Source extraction (pure reader over `.planning/`)

The reader builds entities from raw text, **not** from `roadmap_crud`'s
heading model: that parser sees max phase 15 on the current ROADMAP
while the document's true max is 28 (n5 §3, proven). Frozen extraction:

- **Phases:** union of `^### Phase (\d+):` headings and
  `^- \[[ xX]\] Phase (\d+):` checklist lines — the `raw_max` scan of
  n5 §3. Checkbox `[x]` = planning-complete candidate (§2.4), `[ ]` =
  not complete. A phase appearing in both is one entity (heading wins
  for title, checklist wins for checkbox state).
- **Milestones:** `^## Milestone v(\d+):` headings
  (`roadmap_crud.py:30` pattern, consistent with the real file) plus the
  Progress ranges they claim. The `## Programme:` Muse block
  (`ROADMAP.md:315`) is swallowed by the preceding milestone in the old
  parser; the reader instead records it as its own programme entity
  keyed `programme:muse` when that heading exists.
- **Graph nodes/steps (n1…n8):** not parseable from `.planning/` today
  (zero in-tree hits for `SPE-49093`/`SPE-4910*`,
  `discovery-planning.md` §10). Node/step identity enters **only** via
  the sync-map record (§2.3), populated by the H-4 parent live-read.
  The reader joins planning entities to map rows; unmapped planning
  entities are reported `unmapped`, never assigned invented ids.
- **Titles:** verbatim planning title text (heading/checklist line,
  trimmed). No title synthesis, no casing fixes.

### 2.2 Mapping table (natural keys, existing rows only)

Natural keys are the historical join keys (`discovery-external.md` §4):
Linear `SPE-<n>`, Graph ID `ut-<hex>-<hex>`, Notion composite
(`Graph ID`, `Level` ∈ {Task, Sub-Issue}, `Step`). Lookup is by these
keys only — never by branch, PR title, repo, or title search.

| `.planning` entity (key) | Notion mirror (composite key) | Linear derived (existing id) |
|---|---|---|
| Programme (the routing programme container) | Programme page/row recorded in sync-map (H-4 read supplies it; none asserted in-tree today) | `SPE-49088` (existing programme parent, brief-stated; live-unverified until H-4) |
| Graph node `n1`…`n8` (= milestone-work node) | `Level="Task"`, `Graph ID=<map.graph_id>`, one row per node (kickoff-created) | `SPE-49093` (n1) … `SPE-49100` (n8), children of `SPE-49088` |
| Step `n1.s1`…`n1.s7` | `Level="Sub-Issue"`, same `Graph ID`, `Step=<1..7>` | `SPE-49101`…`SPE-49107`, sub-issues of `SPE-49093` (n1) |
| Step under `n2`…`n8` | `Level="Sub-Issue"`, `Step=<per-node step №>` | **No id asserted.** Taken only from sync-map rows recorded by kickoff + H-4 read; sync never allocates the next `SPE-` number |
| Phase `Phase N` | Notion row only if the H-4 map records one for that phase; otherwise Notion tracks node/step granularity only and the phase entity is Linear/PR-evidence only | Recorded in sync-map if a sub-issue exists; otherwise no Linear row is created or implied |

Rules: (a) `SPE-49088` is the programme parent; `SPE-49093..49100` are
its graph-node children; `SPE-49101..` are step sub-issues — this
parentage is read back at H-4 and recorded in the map, not assumed
beyond the brief (§2.3 `parent_linear_id` per row, verified on read).
(b) Zero or >1 target rows for a composite key ⇒ dedup rules §2.7.
(c) The map is the *only* place these ranges may be extended, and
extension is a kickoff + live-read act by the parent, never a sync act.

### 2.3 `sync-map.json` — the recorded join (new file, parent-authored)

Path: `.planning/run-ledger/sync-map.json`. Authored **only** by the
parent session's H-4 live-read (n2 H-4 resume condition: recorded
titles/statuses/parents/labels, Graph ID, Step mapping). The helper
validates it; neither sync nor coding waves hand-write live fields
into it. Schema (frozen; `additionalProperties: false` at every level):

```json
{
  "schema_version": 1,
  "h4_resume": null,
  "graph_id": null,
  "notion": {"data_source": null, "fields": {"title": null, "status": null, "pr": null}},
  "linear_status_map": {"not-started": null, "in-progress": null, "done": null, "blocked": null},
  "entities": [
    {"planning_key": "programme:routing", "kind": "programme",
     "linear_id": "SPE-49088", "parent_linear_id": null,
     "notion": null, "planning_dir": null, "pr_ref": null}
  ]
}
```

- `h4_resume`: `null` until H-4 is answered **and** the parent records
  `{recorded_by, recorded_at, note}`. Non-null is the sole unlock for
  live mode (§2.9); it is never set by code.
- `graph_id`: parent-supplied `ut-…` from the planner nudge (EXT-B4:
  absent from local ultrathink state; nudge `graphId=` is the only
  legal source). `null` ⇒ all Notion-bound entities are `unavailable`.
- `notion.data_source`: the configured collection
  (`collection://be3418f0-…` per local ultrathink config,
  `discovery-external.md` §2) as recorded by the parent; `notion.fields`
  names the live property names for title/status/PR as read live —
  **not invented here**, because live property names are
  unverified-remote (EXT-B2). A missing field name ⇒ validation failure
  for Notion-bound payloads (§2.6), never a guessed property.
- `linear_status_map`: semantic status (§2.4) → live Linear status name,
  recorded from the live workflow at H-4. Missing entry ⇒ validation
  failure for that entity, same rule.
- `entities[].notion`: `{"level": "Task"|"Sub-Issue", "step": <int|null>}`
  or `null` (Linear-only entity). `entities[].pr_ref`: `"#<n>"` or
  `null`, from `.planning` PR records only.
- A map with `h4_resume: null` and null live fields is a **valid
  projection-mode map** (`target_missing` per bound entity, §2.5) — the
  canary coding wave ships exactly this shape; the parent completes it
  at H-4 without a code change.

### 2.4 Status lifecycle (derived only from `.planning` state)

Semantic statuses (frozen set): `not-started | in-progress | blocked |
done`. Derivation, first matching rule wins:

| # | `.planning` evidence | Semantic status |
|---|---|---|
| 1 | Phase checklist `[x]` (merge already landed; n5 §1 last row) | `done` |
| 2 | STATE/ledger records the phase blocked on a HITL decision, or runner-independent `parked-hitl` note in `.planning` | `blocked` |
| 3 | A PR ref (`#<n>`) is recorded for the phase/step in `.planning` and the phase is not `[x]` | `in-progress` |
| 4 | Otherwise | `not-started` |

Hard rules: runner `done`/`running`/`verifying` never map to a semantic
status (n5 §1: `done` ⇏ merged). `[x]` written before its merge (the
P-U8 stale-line defect class) is an input defect: the reader emits the
derived status from the checkbox but flags `stale_line_suspect: true`
when STATE also says "pending merge" for the same phase — reported in
sync-state, never auto-corrected by sync (H-2 owns that cleanup).

### 2.5 Per-entity sync states (frozen set, persisted in sync-state)

| State | Meaning (exact) |
|---|---|
| `in-sync` | Last live read-back payload digest (§2.7) equals the projected payload digest; no write was needed or the last write verified |
| `pending` | Entity is mapped and payload-valid, but no completed live comparison/write exists yet (initial state; also the state after a validation failure, error kind recorded) |
| `partial` | Exactly one tracker (Notion xor Linear) is verified against the projection and the other is not (transport failure, missing target, or verify-read failure after a write) |
| `drift` | Live target read-back differs from the projection. `.planning` wins: drift is a correction owed, never adopted as truth. Duplicate live targets (§2.7) are also `drift` with `error_kind: duplicate_target` and **no** writes attempted |
| `unavailable` | Tracker could not be read or written at all (MCP refused/`BLOCKED needs: human-approval`, OAuth absent, network). Reported plainly, never faked as a pass (phase-21 honesty rule; EXT-B1/B2/B5) |
| `unmapped` | Planning entity has no sync-map row (distinct from the five above; never written, escalated to parent/kickoff) |

`target_missing` (map row exists, live lookup finds zero rows) is
`partial` with that `error_kind` — the entity is half-known, not absent.

### 2.6 Payload validation + secret scan (before any live write)

Projected payload per entity (canonical, the only thing ever sent):

```json
{"planning_key": "n1.s3", "title": "<planning title verbatim>",
 "status": "in-progress", "pr_ref": "#62",
 "linear_id": "SPE-49103", "notion_level": "Sub-Issue", "notion_step": 3}
```

Validation (helper-enforced, all must hold or the entity is not
attempted): `title` non-empty after trim; `status` ∈ §2.4 set **and**
present in `linear_status_map` (for Linear) / mappable via
`notion.fields.status` naming (for Notion); `linear_id` matches
`^SPE-\d+$`; `graph_id` (when Notion-bound) matches `^ut-[0-9a-f]+-[0-9a-f]+$`;
`notion_step` is an integer ≥1 iff `level="Sub-Issue"`, else `null`;
`pr_ref` is `null` or `^#\d+$`. **Secret scan:** the canonical payload
bytes must pass the estate's existing high-confidence patterns — the
helper reuses `quality_gate.py`'s secret patterns
(`omp-plugin/scripts/quality_gate.py:11` scope doc, patterns at `:37`
onward; scanned dirs already include `.planning`) by importing its
pattern list, never by copying a second list. A hit ⇒ entity stays
`pending` with `error_kind: secret_scan_hit` naming only file/pattern
(quality_gate never prints values), **no write attempted, no silent
redaction/strip** — a stripped payload is a fabricated payload.

### 2.7 Dedup / no-create / idempotency

- `payload_digest = "sha256:" + sha256(canonical_json(payload))` where
  canonical = `json.dumps(sort_keys=True, separators=(",", ":"),
  ensure_ascii=False)` encoded UTF-8. This is the same digest discipline
  as `verdict_gate.py` evidence hashing (`verdict_gate.py:4-24`).
- Before writing, the executor reads the live target by natural key
  (§2.2). Live fields named by the map (`notion.fields.*`,
  `linear_status_map` inverse) are projected back to a payload and
  digested the same way. Equal digest ⇒ `in-sync`, **zero writes**
  (re-running sync on unchanged `.planning` is a no-op — decision-4
  "stable-key updates, zero duplicates" pattern).
- Lookup finds 0 rows ⇒ `target_missing` (§2.5), no create. Lookup
  finds >1 ⇒ `drift`/`duplicate_target`, no writes to any candidate.
- Sync is update-only for fields in the payload; it never touches
  assignees, labels, descriptions, or any field not in §2.6.

### 2.8 Write order and bounded retry (failed entities only)

Per entity, strictly: validate (§2.6) → Notion write+verify → Linear
write+verify. Frozen exception, from the ultrathink-sync precedent
("tracker down → other tracker still updates", `discovery-external.md`
§3): a **transport** failure on one tracker does not block the other
tracker for that entity (result `partial`); a **validation** failure
blocks both (an invalid projection must not half-derive). Retry set =
entities in `partial`/`drift`(non-duplicate)/`unavailable` only;
`in-sync` entities are never re-attempted. Budget: **3 attempts per
entity per sync invocation** (1 initial + 2 retries), then the entity
keeps its state and the invocation reports it — no unbounded loops, no
sleep-based backoff (MCP calls are synchronous; retry budget, not
timing, is the bound). Exit codes: `0` all attempted entities `in-sync`;
`1` any entity left `partial`/`drift`/`pending`/`unavailable`/
`unmapped` (projection/report succeeded, sync incomplete); `2` usage/
IO/validation-of-map errors (helper taxonomy, cf. `quality_gate.py`
exit-2 convention).

### 2.9 Live-write gating (default-off until H-4 resume)

Three modes, default `projection`:

| Mode | Live reads | Live writes | Entry condition |
|---|---|---|---|
| `projection` (default) | none | none | always available; computes payloads+digests, writes sync-state with `pending`/`unmapped` |
| `live-read` | yes (by parent session via MCP) | none | `h4_resume` non-null in sync-map **and** parent invokes it explicitly |
| `live` | yes | updates only (§2.7–§2.8) | `live-read` conditions **plus** explicit parent invocation |

The helper script itself implements only `projection` (it has no
transport, §1 rule 4); `live-read`/`live` are parent-session MCP
executions of helper-emitted payloads, gated by the two conditions
above. A worker session must never flip `h4_resume`, pass live mode, or
copy credential material into the repo (n2 F-A3, EXT-B5). Until H-4:
mirrors are reported `unavailable`, never faked.

### 2.10 Sync-state artifact

Path: `.planning/run-ledger/sync-state.json`, written atomically
(temp file + `os.replace`, the `runner.py:165-184` pattern frozen in
n5 §1) by the parent session after each invocation; single-writer per
invocation; never hand-edited. Shape (frozen):
`{schema_version:1, mode, generated_from_head:<sha>, entities:[
{planning_key, linear_id, sync_state, payload_digest, attempts,
error_kind|null, checked_at|null}]}`. `generated_from_head` binds the
report to the exact `.planning` commit projected — a stale sync-state
for a moved HEAD is visibly stale, not silently trusted. Tracked in git
as ledger evidence (diffs are the sync history); no `.gitignore` change.

## 3. HITL persisted gate

Today a parked selection is ephemeral: exit 3 + yield object, one
`selections.jsonl` line, no run record (`runner.py:416-428`). Frozen:
the **caller** (parent/orchestrator) persists a question record before
asking the human. The runner is unchanged.

### 3.1 Record schema (frozen)

One JSON file per question in `.planning/run-ledger/hitl/`, filename
`hitl-<id12>.json` where `id12` = first 12 hex of the record digest
(§3.3) — content-addressed, so re-minting the same question is a no-op.

```json
{
  "schema_version": 1,
  "id": "<64-hex sha256>",
  "created_at": "<ISO-8601 UTC, caller-supplied>",
  "source": {"kind": "runner-parked", "ref": "<run_id or selection digest>"},
  "question": "Which tool should run?",
  "options": [{"id": "ci-ship", "label": "ci-ship", "tradeoffs": ["…"]}],
  "evidence": [{"path": ".planning/ROADMAP.md", "sha256": "<64-hex>"}],
  "evidence_digest": "<sha256 of canonical evidence list>",
  "resume_condition": "…",
  "on_answer": {"action": "explicit-redispatch", "tool_option_field": "id"},
  "status": "open",
  "answer": null,
  "supersedes": null
}
```

`source.kind` ∈ `runner-parked | design-packet | merge-gate | sync`.
For `runner-parked`, `question`/`options` are copied **verbatim** from
the runner yield (`hitl.question`, `hitl.candidates[].tool/score/
cues_matched` — `runner.py:417-428`): option `id` = candidate tool name,
`label` = tool name, tradeoffs = `["score <n>", "cues: <…>"]` derived
mechanically from the yield, no editorialising. Evidence digests are
sha256 of file bytes (the `verdict_gate.py` `_digest_file` discipline);
paths are repo-relative and must exist at mint and at answer time.

### 3.2 Minting: exit 3 is the machine signal

`EXIT_BLOCKED = 3` (`runner.py:91`); parked dispatch returns
`(3, {"selection": …, "hitl": {…}})` (`runner.py:417-428`). Frozen caller
duty on exit 3: (1) build the §3.1 record from the yield + the evidence
files the decision turns on; (2) reuse-check (§3.3); (3) write the
record atomically; (4) ask the human exactly the recorded `question`
with exactly the recorded `options`. No second question text, no added
candidates. For a **run record** that later parks
(`selected|running → parked-hitl`, `runner.py:101-104`), `source.ref` =
the `run_id` and the record is the human-decision evidence the
`parked-hitl` resume line already promises (n5 §7: "a human decision is
owed (see the selection rationale)", `runner.py:488`).

### 3.3 Reuse rule (no duplicate questions)

Record `id = sha256(canonical_json({question, options_ids,
evidence_digest, source.kind}))`. Before minting, scan
`hitl/*.json` for the same `id` (or same `evidence_digest`+question):
- found `open` ⇒ reuse it; ask again against the same record;
- found `answered` ⇒ reuse the recorded answer (§3.5), mint nothing,
  dispatch nothing twice;
- not found ⇒ mint. This enforces ONE workbook/step: the same tie with
  the same evidence is asked once, however many workers hit it.

### 3.4 Answer validation

An answer is `{option_id, answered_by, answered_at, note}` written by
the human-facing caller into the record (`status: open → answered`,
atomic temp+rename; answered records are **immutable** thereafter).
Validation, all-or-nothing, in order: (1) record `status` is `open` —
answering an `answered` record with a *different* `option_id` is refused
(`error_kind: already_answered_conflict`); the same option is an
idempotent no-op (returns the existing record). The remedy for a changed
mind is a **new** record with `supersedes: <old id>`, never an edit.
(2) `option_id` ∈ recorded options. (3) `answered_by` non-empty.
(4) Every evidence file still exists and re-digests to its recorded
sha256 — mismatch ⇒ `stale_evidence`, answer refused, a new record must
be minted against the new evidence (evidence changed ⇒ it is a new
decision). (5) `answered_at` parses as ISO-8601 UTC. Any failure leaves
the record byte-identical.

### 3.5 Resume condition (machine-consumable)

`on_answer.action` per kind, frozen: `runner-parked` ⇒ re-dispatch with
the explicit tool (`--tool <option_id>`; n5 §2.3 — the answer re-enters
as explicit dispatch, never as a resumed parked selection; a parked
*run record* instead transitions `parked-hitl → running` only after
validation passes). `design-packet` ⇒ the named gate flips per the
packet's resume condition (n2 §3). `merge-gate` ⇒ re-evaluate the same
SHA (§4, no new evidence accepted for a different SHA). `sync` ⇒ retry
only the named entities (§2.8). A record whose resume condition's
evidence no longer validates (§3.4 rule 4) cannot be consumed — stale
answers are inert, not reusable.

## 4. Merge gate evaluator

### 4.1 Pure, SHA-bound, no executor inside

New helper subcommand `merge-gate` (in the §5 script): pure function of
one JSON input document → one JSON verdict. No network, no `gh` calls,
no writes except optionally the evidence file the caller names (§5).
Input (frozen): `{pr_number, head_sha, required_checks:[{context,
conclusion, sha}], muse:{score, max_score, head_sha, armed,
evidence_ref}, rubric:[{id:"P1".."P5", status, evidence_ref}×5],
intent:"land"}`. Output (frozen): `{eligible: bool, state:
"eligible"|"refused", head_sha, muse_score, rubric:{P1..P5:
"pass"|"fail"|"pending_post_merge"}, blockers:[<codes>], reruns_used:
{<context>: <n>}}`. Every check/verdict input whose `sha` ≠ `head_sha`
is a blocker (`sha_mismatch:<context>`) — evidence from another commit
is not evidence.

### 4.2 Conditions (ALL must hold for `eligible`)

1. `head_sha` is 40 lowercase hex; every `required_checks[].sha` equals
   it; contexts include exactly the required pair `foundation` and
   `Ultrathink Muse Review` (`discovery-ci-quality.md` §2), each
   `conclusion == "success"` on that SHA.
2. Muse verdict record: `muse.head_sha == head_sha`, `muse.score == 5`,
   `muse.max_score == 5`, `muse.armed == true` (auto-merge armed by the
   driver, §4.5), `evidence_ref` non-empty (check-run/comment ref).
   Any shortfall ⇒ refused (`muse_below_5`, `muse_sha_mismatch`,
   `auto_merge_not_armed`).
3. Rubric P1, P2, P3, P5 = `pass` with non-empty `evidence_ref`; P4 =
   `pass` or `pending_post_merge` (§4.3). Any `fail`/missing ⇒ refused.
4. `intent == "land"` recorded by the caller before evaluation
   (EXT-B6/n2 F-A6: watch-vs-land declared explicitly; a watch-only
   task never reaches this evaluator).
5. `score < 5` (Muse) or any P-fail ⇒ **refuse + escalate**: verdict
   `refused`, blockers listed, and the caller mints a `merge-gate`
   HITL record (§3) — silent overrides do not exist, and no waiver can
   waive 5/5 or a red required check (n5 §5; decision 7 "never
   overridable", `STATE.md:84-85`).

### 4.3 Five-point rubric evidence table (adopt-absolute, frozen)

Per-PR evidence recorded in `.planning/run-ledger/merge-evidence/
merge-<pr>-<head_sha12>.json` (caller-written input, §5):

| Point | Requirement | Pre-merge evidence_ref must name | Post-merge |
|---|---|---|---|
| P1 delivered scope | PR diff ⊆ frozen scope | changed-files list + scope digest | — |
| P2 relevant tests | AC-mapped unittests + `--self-test` green on head (`ci.yml:66-109`: 29 self-tests, `catalog_lint`, unittest discover) | head-SHA `foundation` run ref | — |
| P3 unwaived quality gates | zero-new-violation vs merge-base (`(file,rule)` pairs, n5 §5) and zero open waivers | base/head gate counts + waiver list (empty) | — |
| P4 all-green CI on merge commit | `foundation` green on the **merge** SHA | `pending_post_merge` (pre-merge cannot know it) | `pass` only via §4.6 |
| P5 reviewed risk+rollback | Muse review text names risk + squash-revert path | review comment ref with excerpt | — |

Honesty rule (n5 §5): pre-merge `eligible` means P1,P2,P3,P5 pass +
P4 pending + Muse 5/5 armed. A **5/5-complete claim exists only after
§4.6**; until then reports say `4/5 + P4 pending`, never "5/5 done"
pre-merge. Unrun legs are `simulated`/`unavailable`, never `pass`.

### 4.4 Bounded flake re-runs (same SHA, max 2)

The evaluator never re-runs anything (pure). Caller procedure, frozen:
a failed required check on `head_sha` may be re-run (rerun-failed-jobs)
on the **same** SHA at most **2 times per context**; `reruns_used` is
recorded in the verdict input on each evaluation. A re-run that changes
the SHA (new push) is a new evaluation from scratch — budget resets
with the SHA, and old-SHA evidence is void (§4.1). After 2 same-SHA
re-runs still failing ⇒ refused + escalated (§4.2 rule 5); flake budget
is never spent silently or exceeded to reach green.

### 4.5 Executor: discovered armed auto-merge only

The merge executor is the existing driver behaviour and nothing else:
`muse-ci.ts` runs review → fix loop to 5/5 → verdict check → "GitHub
auto-merge armed on pass" (`muse-review.yml:321-325` comment, run at
`:351`). Frozen: the evaluator **never** calls a merge API, never
enables auto-merge, never touches branch protection. `eligible` +
`armed == true` ⇒ the already-armed auto-merge is the landing act; the
caller's job is to watch (babysit `check`/`threads-only` modes, n4 §6)
until it lands. `eligible` but `armed == false` ⇒ blocker
`auto_merge_not_armed`, refuse + report — arming it by hand is a
different, unapproved act. Agents never merge directly (n2 F-A5).

### 4.6 Post-merge verify (frozen sequence, in order)

1. Merge commit is single-parent, subject carries `(#<pr>)` (squash
   shape, `discovery-ci-quality.md` §4).
2. `foundation` conclusion `success` on the merge SHA ⇒ P4 `pass`;
   rubric now 5/5 complete. Red ⇒ P4 `fail`, fix-forward PR, phase NOT
   complete (n5 §5 merge row).
3. Only now: ROADMAP `[x]` + STATE COMPLETE claims (n5 §1 last row —
   the stale-line defect class of §2.4 exists when this is violated).
4. Sync projection re-runs for the affected entities (§2; entity →
   `done` semantics only now).
5. Record the merge-evidence file (§4.3) final state; close any
   `merge-gate` HITL record per §3.5.

## 5. File plan — exact new files vs changed files (smallest change)

**Why any new code at all (rejected: docs/config-only):** digest
equality (§2.7), SHA-binding (§4.1), evidence re-digest (§3.4) and the
secret-pattern reuse (§2.6) must be deterministic and replayable by
another agent without new decisions; hand-projection in prose drifts
silently. **Why one script, not three:** all three gates share
canonical-JSON/digest/atomic-write plumbing; one `--self-test` surface
mirrors the estate's 29-script guard pattern (`ci.yml:66-99`).
**Rejected: a new registry tool entry** — canary excludes it; a tool
row would pull in the n3/n4 cue+corpus obligations (62→63 tools) for a
gate the parent drives by procedure. Revisit only after canary.

| File | New/changed | Content / why |
|---|---|---|
| `omp-plugin/scripts/integration_gate.py` | **NEW** | Pure helper, stdlib-only: `project` (§2.1–§2.8 projection+validation+digests, incl. reused `quality_gate` secret patterns), `hitl-validate` (§3.3–§3.4), `merge-gate` (§4.1–§4.3); `--self-test` with tempfile fixtures. No network, no live mode (§1 rule 4) |
| `tests/test_integration_gate.py` | **NEW** | Fixture tests: projection digest/dedup, validation+secret refusal, HITL reuse/stale/already-answered, merge SHA-binding/rubric/flake-budget refusals (pattern: `tests/test_runner.py`) |
| `.planning/run-ledger/sync-map.json` | **NEW** | §2.3 join record; parent-authored at H-4, shipped in projection mode (`h4_resume: null`) |
| `.planning/run-ledger/hitl/hitl-<id12>.json` | **NEW dir**, generated | §3.1 records; written by callers, tracked as evidence |
| `.planning/run-ledger/sync-state.json` | **NEW**, generated | §2.10 sync report; parent-written per invocation |
| `.planning/run-ledger/merge-evidence/merge-<pr>-<sha12>.json` | **NEW dir**, generated | §4.3 per-PR evidence inputs/outputs |
| `.github/workflows/ci.yml` | CHANGED (1 line) | Add `integration_gate.py --self-test` to the core-tools guard (`ci.yml:66-99`, 29→30 self-tests) |
| `omp-plugin/scripts/runner.py`, `muse-review.yml`, `tools.json`, `verdict_gate.py`, `quality_gate.py` | **UNCHANGED** | Parked shape, armed driver, registry, verdict and secret patterns are reused as-is; `roadmap_crud` writes remain frozen per H-1/n5 §3 regardless of this design |

## 6. Live-write capabilities: default-off summary (H-4 gate)

| Capability | Default | Unlock (all required) |
|---|---|---|
| Sync live reads (Notion/Linear) | off (`projection`) | `h4_resume` recorded + parent invocation (§2.9) |
| Sync live writes (either tracker) | off | live-read unlock + explicit parent `live` invocation; updates only, never creates (§2.7) |
| HITL record minting | **on** (local `.planning` writes only) | — (no live surface) |
| Merge evaluator | **on** (pure, local) | — (no executor surface) |
| Auto-merge arming | unchanged driver behaviour | Muse 5/5 on exact head via existing workflow (§4.5); this design adds no arming path |
| Any direct merge by an agent | forbidden | human-only, outside this design (n2 F-A5) |

## 7. Acceptance criteria (machine-checkable)

- **AC-N6-1** Direction: §1/§2.8 state `.planning` → Notion → Linear,
  never reverse/Linear-first, citing decision 21 superseding decision 8.
  Verification: grep for `never reverse` + `Linear-first` in this file.
- **AC-N6-2** Mapping: §2.2 names `SPE-49088`, `SPE-49093..49100`,
  `SPE-49101..` (n1 steps), the Notion (`Graph ID`,`Level`,`Step`)
  composite, and states sync never allocates ids for `n2..n8` steps.
  Verification: each token greps in §2.2/§2.3.
- **AC-N6-3** Sync states: exactly `in-sync|pending|partial|drift|
  unavailable` (+`unmapped` reporting state) defined in §2.5 with
  `target_missing`/`duplicate_target` error kinds. Verification:
  §2.5 row count = 6.
- **AC-N6-4** Validation+secrets: §2.6 freezes payload regexes and
  reuse of `quality_gate.py` patterns with refuse-not-strip on hit.
  Verification: `quality_gate.py` cited in §2.6 and §5.
- **AC-N6-5** Dedup/retry: §2.7 no-create + digest no-op; §2.8 budget
  `3 attempts` (1+2), failed-only retry, exit codes 0/1/2. Verification:
  tokens `3 attempts`, `target_missing`, `sha256:` present.
- **AC-N6-6** HITL: §3.1 schema fields all present (`evidence_digest`,
  `resume_condition`, `on_answer`, `supersedes`); exit-3 minting from
  `runner.py:416-428`; reuse by content digest; answer rules
  (different-option refusal, stale-evidence refusal, immutable
  answered). Verification: field-name greps over §3.1–§3.4.
- **AC-N6-7** Merge gate: §4.2 conditions include exact-head SHA
  binding, `foundation` + `Ultrathink Muse Review`, Muse `5/5` +
  `armed`, `intent:"land"`; §4.3 P1–P5 table with P4
  `pending_post_merge` honesty; §4.4 max-2 same-SHA re-runs; §4.5
  executor = armed auto-merge only (no merge API); §4.6 five
  post-merge steps. Verification: token greps per subsection.
- **AC-N6-8** File plan + gating: §5 lists exactly 2 new code/test
  files, 1 new helper script, config/generated paths, 1 one-line
  `ci.yml` change, and the unchanged set (**incl.** `runner.py`);
  §6 every live-write row default-off until H-4. Verification: §5 table
  row count; `default-off` in §6 heading.
- **AC-N6-9** No new decisions needed: every live field this design
  does not assert (Notion property names, Linear status names, Graph
  ID, n2–n8 step ids) is routed to the §2.3 sync-map/H-4 record with a
  named failure mode if absent. Verification: `unverified-remote`/
  `never guessed`/`validation failure` tokens in §2.3/§2.6.

## 8. Forbidden-actions carryover (binds the coding wave)

F-A3 (no live creates; no live writes until H-4 resume; no credential
material in repo), F-A5 (no agent merges/auto-merge arming; no unrun
5/5 claims), F-A6 (no land handling without recorded `intent:"land"`),
F-A7 (no Linear-first sequencing) from `design-n2-ambiguities.md` §4
apply verbatim to everything in §2–§4. Plus n6-specific: **F-N6-1** —
the helper must contain no network/live-write code path at any flag
value (projection purity is testable: self-test asserts no transport
imports); **F-N6-2** — no worker may set `h4_resume` or author live
fields in `sync-map.json` (parent session only).

Method: static reads/greps only; no gates, formatters, or suites run
(per assignment). This file is the sole write of this task.
