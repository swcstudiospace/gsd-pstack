# Spike: suite idempotency verification (suite-verify)

Result: **all three drills PASS.** No failures to report.

Scope: idempotency of the suite root lifecycle mapping (`status/run/resume/audit/help`
over existing commands, no new user syntax) and the ralph-exec hardening rules
(loop invariant = frozen plan hash per Sub-Issue; cap 5 then HITL; stall after
2 consecutive no-delta iterations; carryover = patch + failing logs only;
resume key = plan-hash + iteration count, reruns skip completed; plan edits
inside the loop forbidden -> HITL).

Sources read first:

- `omp-plugin/docs/command-suite.md`, sections "Root lifecycle mapping" and
  "ralph-exec hardening".
- `.planning/STATE.md` (milestone v1 gsd-poteto, phase 1 in progress).

Method: all drills ran against scratch state in `/tmp` (never the repo).
Repo side effect of this spike: this file only.

---

## Drill 1 — empty-state: all phases done -> explicit no-op, zero side effects

Setup (in `/tmp/suite-verify-empty`):

- Wrote `state.json` with every plan `status: "done"` (phase 1, plans
  `01-repo-foundation` and `02-adapter`).
- Snapshotted directory listing + file mtimes before the check.

Command / output (exact):

```text
suite-verify: no-op — all phases done, zero side effects
exit=0
before=['state.json']
after=['state.json']
mtimes-unchanged=True
```

Trace:

- Check collected open plans = `[p for plans if status != "done"]` -> empty,
  so it printed the explicit no-op line and returned 0 instead of dispatching
  any run/resume/audit work.
- `before` vs `after` listings identical; mtimes unchanged -> zero side
  effects (no files created, modified, or deleted in the scratch dir).

Verdict: **PASS**.

## Drill 2 — duplicate-retry: same stable key twice -> single row, no duplicate

Key construction: `stable_key = phase + ":" + step + ":" + plan-hash[0:12]`,
where `plan-hash = sha256(frozen plan text)[0:12]`. The frozen plan text is
the loop-invariant Sub-Issue plan (`phase=1, plan=02-adapter,
frozen-at=w1b` here). Same phase + same step + same frozen plan -> same key,
so a retry is `INSERT OR IGNORE` on the key's primary-key row.

Setup (in `/tmp/suite-verify-dedup`): sqlite `store.db`,
`ops(key PK, phase, step, plan_hash)`.

Command / output (exact):

```text
key=phase-1:apply-plan:b0d15f1e83de plan_hash=b0d15f1e83de
attempt=1 rows=1
attempt=2 rows=1
final-rows=[('phase-1:apply-plan:b0d15f1e83de', 'phase-1', 'apply-plan', 'b0d15f1e83de')]
```

Trace:

- Attempt 1 inserts key `phase-1:apply-plan:b0d15f1e83de` -> `rows=1`.
- Attempt 2 re-inserts the identical key -> `INSERT OR IGNORE` is a no-op ->
  `rows=1`, `final-rows` holds exactly one row.
- A different plan text would hash differently and yield a different key
  (correct: new work, new row); an identical retry never duplicates.

Verdict: **PASS**.

## Drill 3 — resume-key: interrupted ralph-exec at iteration k resumes, skips k completed

Hardening rules walked: resume key = `plan-hash + ":iter-" + N`; reruns skip
completed iterations; loop invariant = frozen plan hash (mismatch -> HITL,
no resume); cap 5; stall = 2 consecutive no-delta iterations -> Blocked +
HITL; carryover = patch + failing logs only.

Setup (in `/tmp/suite-verify-resume`): `progress.json` with
`plan_hash=b0d15f1e83de` (same frozen plan as drill 2), `completed=[1,2,3]`,
`max_iterations=5` — i.e. interrupted at k=3.

Decision trace (exact):

```text
plan_hash=b0d15f1e83de
interrupted-after-k=3 completed=[1, 2, 3]
plan-hash match b0d15f1e83de -> loop invariant holds (plan edits forbidden, scope change -> HITL)
iter 1 key=b0d15f1e83de:iter-1 -> SKIP (completed)
iter 2 key=b0d15f1e83de:iter-2 -> SKIP (completed)
iter 3 key=b0d15f1e83de:iter-3 -> SKIP (completed)
iter 4 key=b0d15f1e83de:iter-4 -> RUN (first incomplete; cap=5)
stall-check: completed grew 0->3 across last runs, delta>0 -> not stalled (2-consecutive-no-delta rule not triggered)
carryover: patch + failing logs only -> resume passes no other state
```

Trace notes:

- Plan-hash match confirms the loop invariant; a mismatch would route to
  HITL per "plan edits inside the loop forbidden" instead of resuming.
- Iterations 1–3 resolve their resume keys against the completed set and
  SKIP; iteration 4 is the first incomplete key and RUNs. Iterations already
  done are never re-executed.
- Cap (5) still bounds the resumed run; stall rule does not fire here
  because completed grew (delta > 0); carryover stays patch + logs only.

Verdict: **PASS**.
