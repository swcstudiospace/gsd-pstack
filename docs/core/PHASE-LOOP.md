# Phase loop: attachment dispatch and worker failure routing (`phase_loop.py`)

v20 phase 84. The `/gsd-poteto` phase loop runs a phase as steps (discuss ->
plan -> execute -> audit) with one worker per step. Around those steps it
dispatches the skill-chains manifest's attachments at the four invocation
points declared by `omp-plugin/registry/skill-chains.json`, in order:

| order | invocation point | wrapped step |
|---|---|---|
| 1 | `pre-discuss` | discuss |
| 2 | `post-plan` | plan |
| 3 | `post-execute` | execute |
| 4 | `phase-audit` | audit |

`step_report()` reports one worker per step; an attachment is extra work
around a step and never spawns a second worker for it.

## Attachment rules

- No manifest at all -> every point reports `no_manifest` (exit 0). The
  plain `/gsd-poteto` behaviour is unchanged (empty-registry regression). A
  manifest file containing JSON `null` is a `findings` error (exit 1).
- A point with no entry for the subcommand reports `not_attached` with the
  reason `no_entry_at_point`.
- Lower-precedence entries at the same point are recorded under `skipped`
  with the reason, never dropped silently.
- A verification-participating entry that fails is a `verification_failed`
  gate failure (exit 5) — it is never downgraded to a skip.
- An entry with `failure_policy: degrade` (non-verification) that fails is
  recorded `degraded` with its reason (the failing entry id and the reason
  text from the run envelope), the point continues (exit 0, status
  `partial`), and `dispatch_phase` reports `partial` when any point degraded.
- A non-ok run without an `error` key carries its `findings` joined into the
  reason; a failing chained entry is surfaced as `failed_entry` and marks
  `verification_participating` true on exit 5.
- `dispatch_phase` stops at the first point that is not exit 0.
- When several points fail, severity ranks verification (5) above chain (6),
  workbook (4), skill (3), usage (2) and findings (1).
- Other failures keep the skill_chains class code: `3` skill_failed, `4`
  workbook_failed, `6` chain_error, `1` findings (invalid manifest), `2` usage
  (missing required `goal`/`phase`).

Each attachment record carries `subcommand`, `point`, `entry_ids`,
`verification_participating`, `failure_policy`, `skills`, `workbooks`,
`run_status`, `exit_code`, `status` and an optional `reason`.

## Worker failure classification

`classify_worker_failure(exit_code, payload)` returns `None` for ok, a
declared `payload["failure_class"]` (a string) when it is one of the
core_contract classes, `config` for a usage error (exit 2) and `deterministic`
otherwise. `phase` must be a positive integer when given.
`route_worker_failure` returns the core_contract route:

- `transient` -> `retry` (bounded by `max_attempts: 3`)
- `deterministic` -> `escalate` (with the evidence)
- `blocked_on_human` -> `hitl`
- `config` -> `preflight_stop`

`run_with_retry(fn, classify=None, sleep=time.sleep)` calls `fn(attempt)` ->
`(exit_code, payload)` and retries only transient failures; backoff is bounded
by `BACKOFF_SECONDS = (1, 2, 4)`; every other class returns after one attempt.
It returns `(exit_code, payload, attempts)`.

Given `graph=` (a `phase_graph.PhaseGraph`) and `node=`, each attempt is a
recorded transition and each failure a hold, so the count is folded from the
node's history and survives a restart, including an attempt that never
reported. A spent budget returns exit 1 without calling `fn`; reproposing the
node starts a new cycle.

## Exit codes (`core_contract` module `phase_loop`)

`0` ok, `1` findings, `2` usage, `3` skill_failed, `4` workbook_failed,
`5` verification_failed, `6` chain_error.

## CLI

```
python3 omp-plugin/scripts/phase_loop.py points
python3 omp-plugin/scripts/phase_loop.py dispatch --point post-plan --goal "..." --phase 83 [--subcommand NAME] [--root R]
python3 omp-plugin/scripts/phase_loop.py dispatch-phase --goal "..." --phase 83 [--root R]
python3 omp-plugin/scripts/phase_loop.py classify --exit 5
python3 omp-plugin/scripts/phase_loop.py --self-test
```
