# Milestone v8 "Dispatch chain" — REQUIREMENTS (frozen at commissioning)

Criteria source for phases 34–37. Each AC maps to evidence at
closeout (phase 37 audit). Constraints: CONTEXT.md §5.

## AC-COMMISSION (phase 34)

1. ROADMAP.md carries a v8 section (phases 34–37, goals, success
   criteria) and STATE.md records the commissioning + decision 30;
   both truthful about v1–v7 complete and Muse parked.
2. Phase 34 CONTEXT.md + REQUIREMENTS.md exist; this canary PR
   carries no code changes (docs + tracking only).
3. Linear: exactly one v8 parent issue + 4 sub-issues (stable keys
   `[v8-p34]`…`[v8-p37]`) in team SPE, deduped on rerun; IDs and
   URLs recorded in STATE.md Tracking (v8).
4. Notion: the existing milestone page carries a v8 section
   mirroring phase status and linking the Linear issues; URL
   recorded in STATE.md Tracking (v8).

## AC-WIRE (phase 35)

1. Registry grows 71 → 77: one entry per orphaned tool
   (`workbook-sync`, `cursor-brief`, `lifecycle-next`,
   `poteto-explain`, `review-gate`, `sync-ledger`), each with
   `suite_entry: null`, selection cues, `entry_point` type `code`
   pointing at its script, and artefact legs (script + test suite)
   that resolve. `tool_registry.py` validation and `catalog_lint.py`
   exit 0.
2. Selection corpus: one positive per new tool (designed route,
   score margin ≥ 2 over any materially different rival); the
   frozen-22 outcomes and the sole remaining xfail (programme
   brief) are unchanged.
3. CI `Core tools guard` gains `py_compile` + `--self-test` for each
   of the six scripts; the self-tests pass on the CI runner shape
   (stdlib only, tempfile fixtures).
4. `command-suite.md` "Core tools" table gains one row per tool
   (script, role, invocation) — no new trio entry (no router/TS
   change; twin parity stays 33).
5. Full unittest suite green (no regression in the 1579-test
   baseline shape); no `.planning/` writer added outside GSD-Core's
   own writers (single-writer scan stays green).

## AC-FANOUT (phase 36)

1. `omp-plugin/scripts/fanout_dispatch.py` lands: stdlib-only,
   deterministic, `--help`/`--self-test`, exit-code contract
   documented in the docstring; `tests/test_fanout_dispatch.py`
   green (happy/edge/failure paths, isolated tempfile fixtures).
2. Binding: an N-unit assignment naming N distinct tools produces
   N run records via `runner.dispatch` (record-before-work), N
   kickoff texts whose line 1 is exactly `Read your Omp worker
   brief (assignment + ROLE/directives) before anything else.`,
   and N per-unit assignment files each carrying exactly ONE
   workbook's steps copied verbatim from the resolved registry
   playbook leg with source-path attribution.
3. Refusals (never guesses): ambiguous selection parks the unit
   for HITL with candidates attached; a same-tool collision parks
   the later unit naming the live holder (runner single-active-slot
   contract preserved); a selected tool with no playbook leg parks
   the unit (no workbook invented); an unknown explicit tool name
   is a usage error. Parked units create no run record.
4. Join: per-unit evidenced verdicts (leg declared by the tool's
   registry record, result pass, checks with command-exit-0 or
   existing-artefact evidence) transition each run
   verifying → done; a failing or evidence-free verdict is refused
   with the record untouched; the join report lists every unit's
   outcome.
5. `--dry-run` mutates nothing (no run records, no selection log,
   no files) and is byte-identical on re-run.
6. Real-artifact drill: a 5-unit assignment routes to 5 distinct
   subcommands bound to 5 distinct workbooks from the LIVE registry
   and playbook tree; evidence (manifest + kickoffs + join report)
   filed under the phase dir; registry grows 77 → 78
   (`fanout-dispatch`, kind swarm).
7. Wiring prose: SKILL.md "Swarm workpool fan-out" and
   `workbook-routing.md` reference the binding tool and its
   contract; `command-suite.md` "Core tools" gains its row; CI
   guard gains its compile + self-test. No new user syntax.

## AC-TRACK (phases 34 + 37)

1. Linear sub-issues move with phase status (in progress → done)
   as phases land; the parent carries the milestone summary at
   closeout; stable keys prevent duplicates on rerun.
2. Notion v8 section mirrors the same status at each phase boundary.
3. The live-write authorization (owner instruction this run) is
   recorded as a STATE decision; `sync-map.json` gains the H-4
   live-read confirmation at phase 37 so `sync_ledger.py apply`
   can run against the injected client (projection stays the
   default; no network code enters the ledger itself).

## AC-SHIP (every phase)

1. One PR per phase, opened ready for review (never draft); title
   `type(scope): subject`; body ≤ 40 lines with the worker-brief
   headings (Why / What changed / Scope / Tradeoffs / Blast Radius /
   Verification, empty ones dropped).
2. Merge gate: Muse 5/5 (incumbent reviewer, pin `1f7eafd4`) +
   green `foundation`; the driver arms auto-merge; no override,
   no claimed score for a review that did not run. HITL only on
   red/at cap.
3. STATE.md + ROADMAP.md updated after each phase; CHANGELOG entry
   at closeout.

## AC-CLOSE (phase 37)

1. Milestone audit maps every AC above to evidence (file/command
   output); zero unmapped criteria.
2. Final head: full suite green, `catalog_lint` exit 0 (78 tools),
   corpus frozen outcomes unchanged, fan-out drill re-run
   byte-identical (determinism proof).
3. ROADMAP v8 progress fully checked; STATE decision records v8
   complete with per-phase PR evidence; trackers reflect done.
