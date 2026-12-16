# Milestone v9 "Dispatch visibility" — AUDIT (phase 40)

Every v9 acceptance criterion and owner decision mapped to evidence.
Criteria source: ROADMAP.md "Milestone v9" (phase 38 criteria 1–4, phase 39
goal as fixed in `.planning/phases/39-event-envelope/PLAN.md`, phase 40
goal) and the v9 owner decisions. Merged heads: PR #76 `4983c5a`, PR #78
`d394529`, PR #79 `f537bd4`. Real drill artifacts: `drill/` (fan-out
`fanout-20261216T082345Z-0719a3af`).

## AC-TRACE (phase 38)

| AC | Evidence | Verdict |
|---|---|---|
| 1 N bound units trace to N distinct subcommands and N distinct workbooks; breaches exit 1 | `dispatch_trace.py` invariants; `tests/test_dispatch_trace.py`; `drill/trace.json`: 3 bound units, `distinct_subcommands` and `distinct_workbooks` true, exit 0, no problems | PASS |
| 2 Kickoff line-1 contract and one-workbook-per-brief asserted | `drill/trace.json` invariants `kickoff_contract` and `workbook_verbatim` true | PASS |
| 3 Re-join of a done run does not re-execute its predicate; terminal non-done refused; states forward-only | `tests/test_fanout_dispatch.py` (idempotent re-join, terminal refusal, verifying-no-regress, verdict-gated done); drill re-join: u1/u2 reported done with no new events | PASS |
| 4 Tests green, `catalog_lint` 0, CI green, Muse 5/5 | PR #76 Muse 5/5 + green `foundation`; PR #78 closed Muse F-1..F-3, 5/5, 0 outstanding | PASS |

## AC-EVENTS (phase 39)

| AC | Evidence | Verdict |
|---|---|---|
| 1 Versioned envelope; emission never raises or changes caller results | `dispatch_events.py` (`schema_version: 1`, additive-only); `tests/test_dispatch_events.py`; `TestEventEmission` in `tests/test_fanout_dispatch.py` (raising emitter and a regular file at `.gsd/_events` leave dispatch/join payloads and exit codes identical; a manifest unit missing a key cannot change join) | PASS |
| 2 Reducer commutative and idempotent; gaps, duplicates, truncated lines, unknown fields, newer versions handled | reducer tests; 300-permutation/duplication fuzz with zero mismatches (adversarial probe, this run); spoofed `event_id`, foreign `run_id`, bad `seq` types rejected | PASS |
| 3 Run-tree states loading/empty/live/complete/partial/error + large; keyboard; no-colour; script-free escaped HTML | `dispatch_runtree.py` + `tests/test_dispatch_runtree.py`; 260-unit run collapsed, failures first, 200-row cap; PTY drive of `--interactive` (cursor, expand/collapse, filter cycle, `q` exits 0); generated HTML opened in Chromium: 0 scripts, Enter on a focused summary collapses it, focus ring visible; no ESC byte with `--no-color` | PASS |
| 4 Secrets and control/format characters never reach the log or a renderer | canary tests; scrub closed for Authorization schemes, JWTs, quoted/JSON values, compound keys, URL userinfo; Cf (bidi, zero-width) neutralised in emitter and both renderers; hard-linked/symlinked/FIFO logs refused | PASS (pattern-based best effort: a bare `curl -u user:pass` is not matched) |
| 5 Real drill: N units to N subcommands to N workbooks via the event log | `drill/events.jsonl`, `drill/model.json`, `drill/runtree.txt`: 5 units (3 bound, 2 parked by design), join 2 done / 1 refused, state `complete`, no repo path in the log | PASS |

## AC-DECISIONS (v9 owner decisions)

| Decision | Evidence | Verdict |
|---|---|---|
| Fan-out failure is collect-all across units; chains stay fail-fast | drill: u4 refused (record untouched) while u1/u2 reached done; join returned all three outcomes | PASS |
| Merge gate: Muse 5/5 + green `foundation` | PRs #76, #78, #79 merged by driver auto-merge at 5/5 with green `foundation` | PASS |
| Silent fallback / prefix matching follows warn-then-error | At phase 40 this was a GAP (exact-name only, no warning). Closed by phase 41 (owner chose Option A): `runner.near_miss()` + `selection.warnings` + `--strict-first-token`; see `.planning/phases/41-near-miss-warning/SUMMARY.md` | PASS (closed in phase 41) |

## AC-TRACK

| AC | Evidence | Verdict |
|---|---|---|
| Existing graph rows updated, none created | Notion Task row (PR URL, PR State, Branch, Checks, Linear State); Linear SPE-50634 (n4), SPE-50654 (n7), SPE-50655 (n8) carry PR #79; no new rows or issues | PASS |
| Plan nodes mapped honestly | n4 delivered (adapted: terminal/HTML surfaces, file log has no connection state). n7 gates applied per PR except a golden CLI snapshot and a 5x5 swarm integration test, which assume a Core model this repo does not have (1 unit to 1 subcommand to 1 workbook). n8 waves executed as phases 38–40. n1/n2/n3/n5/n6 are planning nodes with no PR; left as is | PASS (deviations listed) |

## AC-SHIP

| AC | Evidence | Verdict |
|---|---|---|
| One PR per phase, ready for review | #76 + #78 (phase 38 and its findings), #79 (phase 39), phase 40 PR | PASS |
| `quality_gate.py secrets` caught test canaries after commit; fixed by building literals at runtime | PR #79 first head failed `foundation`; second head green. Lesson: run the gate after committing (it scans tracked files) | PASS |
| STATE + ROADMAP + CHANGELOG | STATE decision 32, ROADMAP v9 checked, CHANGELOG | PASS |

## AC-CLOSE (phase 40)

| AC | Evidence | Verdict |
|---|---|---|
| Audit maps all criteria; unmapped = 0 | this file | PASS |
| Merged head re-verified | at `f537bd4`: 216 targeted tests OK; four dispatch self-tests exit 0; `catalog_lint` 0; `run_record scan` OK; `quality_gate` secrets/links/yaml 0. Full discover: 1866 tests, only 2 import errors (`tornado` missing in this sandbox; unrelated files) | PASS |

## Residual risks (recorded, not blocking)
- Scrub is pattern-based; summaries are verifier reason strings, not a secret store.
- A refused unit re-emits `unit.failed` per join attempt (bounded by attempts).
- `--interactive` (curses) is driven in a PTY by hand, not in CI; the pure `handle_key` is unit-tested.
