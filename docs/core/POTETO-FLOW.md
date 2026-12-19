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
  enqueued and paused through `hitl_queue`. The next run calls
  `hitl_queue.resume(scope)` and, once the human answered, resumes
  `agentic_verify` and re-runs the worker to record new evidence.
- A refused merge is retried on the next run (`_merge_pending`), while
  `ensure_pr` adopts the existing PR branch.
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
string (blocked reasons, HITL questions, PR body, the report `goal`) through
`core_contract.redact(text, canary=...)`.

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
