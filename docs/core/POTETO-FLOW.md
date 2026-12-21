# Single-entrypoint phase flow (`poteto_flow.py`)

v20 phase 85. One call drives the outstanding phases of `.planning/ROADMAP.md`
through the Core steps in order with no manual step between them:

```
preflight (read-only, fail-closed)
  per outstanding phase, in roadmap order:
    pre-discuss attachments
    -> worker step (the phase's discuss/plan/execute/audit work)
    -> post-plan attachments -> post-execute attachments -> phase-audit attachments
    -> verification gate (agentic_verify)
    -> issue sync (Linear issue + Notion mirror)
    -> PR ensure + merge (pr_merge)
    -> complete
```

Outstanding phases are the unchecked `- [ ] Phase N` checklist lines of
`ROADMAP.md`; `phase_key` is `N-slug` from the phase title. A roadmap with no
outstanding phase is a clean no-op (exit 0, no state written).

## Worker hook

The worker step is supplied by the caller — `work(phase) -> (exit_code, payload)`
where `phase` is `{"number", "title", "phase_key"}`. The orchestrator (or a
test) injects it, so the flow itself contains no model call and no network
code. External clients (`linear`, `notion`, `pr_client`, `guard`) are injected
the same way.

## State and resume

State lives in `.gsd/_flow/run.json` (atomic write, schema version 1); a
record per phase: `status`, `points` (per invocation point: status, exit code,
attachments, skipped, `done`), `worker` (`done`, `exit_code`, `attempts`),
`verification`, `sync`, `pr`, `merge`, `hitl_answers`, `blocked_reason`.

- A point recorded `done` is not dispatched again on resume.
- A phase whose status is `complete` is skipped (`already_complete`).
- A `blocked_hitl` phase pauses the run (exit 3); the HITL question is
  enqueued and paused through `hitl_queue` with scope forced to
  `phase:<phase_key>` and a fresh statement per block (`[block N] ...`) so a
  second block never reuses an answered question. A malformed worker-supplied
  question falls back to the default question. The next run calls
  `hitl_queue.resume(scope)` and, once the human answered, resumes
  `agentic_verify` (only when its status is `blocked_hitl` or
  `verification_failed`) and re-runs the worker to record new evidence.
- The phase is retried on the next run when the PR was configured but not
  merged (`pr_configured` without `merge_ok`), when a recorded merge was
  refused, or when a sync recorded pending items; `ensure_pr` adopts the
  existing PR branch and a `merged` PR state (or an `already_merged` refusal)
  is recorded as merged without calling merge again. A `restore_failed`
  blocker stops retry and is reported.
- State is saved after every step (`persist()`), so a crash keeps the points,
  worker, gate, sync and PR that already completed.
- Linear/Notion outage is degraded: the pending sync is recorded by
  `issue_sync` and the phase work continues (`report["degraded"] = true`).
- Re-running adopts existing issues, Notion pages and PRs by
  correlation token / head branch; verified twice-run creates nothing new.

## Completion rule

A phase completes only on a passing verification gate for the current phase
digest. No `agentic_verify` state for a phase is `verification_failed`
("no verification claims recorded for the phase", exit 5) — never a silent
complete. A verification-participating attachment failure (exit 5) or a
deterministic gate failure stops the run at that phase.

## Secret canary

The flow reads `GSD_CANARY` from the environment and scrubs every persisted
string (blocked reasons, HITL questions incl. option labels/consequences, PR
body, PR error, preflight findings, the report `goal`) through
`core_contract.redact(text, canary=...)`. Sync pending items are stored as a
count only. `run(skip_gh=...)` defaults to `False` (the CLI `--skip-gh`
flag still skips the `gh` check).

## Exit codes (`core_contract` module `poteto_flow`)

`0` ok (or noop/degraded), `1` findings (preflight failure, worker failure,
refused merge, attachment failure), `2` usage, `3` blocked (HITL answer
pending), `5` verification_failed.

## CLI

```
python3 omp-plugin/scripts/poteto_flow.py status [--root PATH]
python3 omp-plugin/scripts/poteto_flow.py run [--root PATH] [--goal TEXT]
                          [--milestone KEY] [--from N] [--to N] [--skip-gh]
                          [--require-env NAME ...]
python3 omp-plugin/scripts/poteto_flow.py --self-test
```

## Duet bridge (`duet-poteto.sh`)

Claude Duet runs `/gsd-poteto` on the VPS through `omp-plugin/scripts/duet-poteto.sh`:
`run <project>` starts `omp -p "/skill:gsd-poteto <args>"` in the project, with the
arguments read from `<runs>/<project>/args.txt`; `status`, `answer` and `log` wrap
`poteto_flow.py status`, `hitl_queue.py answer` and the newest run log.

`POTETO_READONLY=1` makes a run read-only: omp is started with
`--no-tools --tools=read,grep,glob --no-session`, so it can read, grep and glob but
cannot edit, run a shell, use git or open PRs, loads no MCP servers or extensions, and
saves no session. Duet uses it for status and plan-only asks. The run log's first line
ends in `, read-only` when it is on.

`POTETO_ROOT` (default `/root/src/repos`), `POTETO_RUNS_DIR` (default
`<root>/duet-loop/runs`) and `POTETO_MAX_TIME` (default `12h`) configure it. Exit codes
are omp's own, and `2` is usage. Tests: `tests/test_duet_poteto.py`.
