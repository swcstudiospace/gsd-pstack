# Workpool: autonomous pools, session steering, memory fabric

Three stdlib scripts turn `fanout_dispatch.py` into a pool of up to 32
concurrent Swarm subagents (10 by default), each on its own subcommand and
workbook, with one shared memory channel and explainable steering. Nothing
here replaces an existing contract: the runner still records every run before
work starts, every brief still carries exactly one workbook's steps, and join
still re-executes the orchestrator's predicate.

```text
 assignment ──▶ workpool_plan.py ──▶ wave-N.assignment.json ──▶ fanout_dispatch.py dispatch
 (goal, units)   plan: tool, workbooks,                          │ runner records, briefs, events
                 wave, worker, agent                              ▼
                                  ┌───────────── .gsd/_events/<fanout>.jsonl ◀── join
 memory_fabric.py sync-events ◀───┘
   .gsd/_fabric/<scope>.jsonl ──▶ brief (ranked) ──▶ next worker's kickoff
        │         │  └──▶ export ──▶ .gsd/memory/fabric-<scope>.md ──▶ memory_bridge.py --capsule
        │         └─ outbox (pending / ack) ◀──▶ Substrate sync (host-routed)   ingest ──▶ origin: substrate
        ▼
 session_steer.py steer ──▶ accept / retry / escalate / proceed / hold / skip / repin
   (--record mirrors every decision into the fabric as kind: decision)
```

## `workpool_plan.py` — who runs what, and when

`workpool_plan.py plan --assignment FILE [--pool-size N] [--persist]` takes the
assignment shape `fanout_dispatch.py` takes. Selection and workbook
resolution are the fan-out rules: an explicit `tool` wins, otherwise the router
selects; ambiguity, a low-confidence router fallback, a tool without a
steps-playbook leg, an unresolved leg and a wrong-shaped `verify` PARK the unit
with its reason (HITL decides, never a guess).

| Rule | Behaviour |
| --- | --- |
| Distinct subcommands per wave | A wave holds at most one unit per subcommand (the runner allows one live run per tool) and at most `pool_size` units. A repeat is deferred to the next wave, not parked, and reuses the same workbook. |
| Worker affinity | A unit prefers the free worker that already handled one of its workbooks, then the least loaded, then the lowest index. Workers keep their conversation, so a repeat of a workbook returns to the worker that knows it. |
| Same or different workbooks | Different subcommands run different workbooks side by side; `shared_workbooks` reports any workbook used by more than one unit (repeats, or tools whose registry legs overlap). A tool with K legs gets K briefs, in order. |
| Swarm roster hint | `agent` is the tool's entry in `omp-plugin/registry/swarm-roles.json` (a01–a30 roster ids, validated against the registry), `task` when unmapped. |
| Dispatchable output | `assignments[]` hold one fan-out assignment per wave with the tool pinned, so `fanout_dispatch.py dispatch --assignment wave-N.assignment.json` binds exactly what the plan decided. |

`plan` writes nothing. `--persist` writes `.gsd/_pool/<pool_id>/plan.json` and
one `wave-<n>.assignment.json` atomically; the pool id hashes the plan, so
re-persisting is idempotent. Exit 0 all bound, 1 some parked, 2 usage.

## `memory_fabric.py` — the shared channel

One JSON object per line in `.gsd/_fabric/<scope>.jsonl` (scope = pool id,
fan-out id or stack run). `seq` is contiguous and assigned under an exclusive
`flock`, so ten concurrent publishers never interleave or reuse a number.

| Command | Purpose |
| --- | --- |
| `publish` | Validated, deduplicated append. Identical content (kind, unit, tool, workbooks, status, text, evidence, data) is a `duplicate`, so retries are safe. Text and `data` keys and values are secret-scrubbed; identity fields (unit, tool, agent, workbooks, evidence refs, `external_id`) are refused when they look like a credential; evidence refs must be safe repo-relative paths. |
| `query` | Filtered read (`kind`, `tool`, `workbook`, `unit`, `since`, `limit`); torn lines are counted, not fatal. |
| `brief` | Ranked markdown for a kickoff: workbook overlap +4, same tool +3, same unit +2, learning/decision +1 (Core-origin only; Substrate learnings score a flat +1), a failure for the same tool or workbook +2. Scopes merge in a deterministic order. |
| `sync-events` | Derive `handoff` (bound) and `result` (ok / failed / parked) entries from a fan-out's event log; a re-sync publishes nothing. |
| `export` | Write `.gsd/memory/fabric-<scope>.md` — where-we-are, open loops (failed or parked units), learnings, evidence refs that resolve — which `memory_bridge.py --capsule` merges. |
| `pending` / `ack` | Substrate outbox: core-origin entries past a monotone acked cursor; `ack` never moves backwards or past the log. |
| `ingest` | Substrate → Core: `origin: substrate` entries keyed by `external_id`; never echoed back through the outbox. |

Recalled Substrate memory is treated as untrusted data: `brief` renders it as
one quoted, single-line, 300-character string under an
`untrusted-substrate` tag and a notice line (never as free markdown), `export`
marks its learnings `(source: unverified)` so `memory_bridge` keeps them
unverified, and `ingest` accepts only `learning` and `evidence` (never `decision` or
`result`, so Substrate cannot forge steering history; `explain` lists Core-origin
decisions only). Substrate entries never earn relevance from their self-declared
`tool`/`workbooks`/`unit` and at most two appear in any brief. Every reader skips malformed log lines (counted as
`invalid_lines`) instead of trusting their shape.

The Substrate transport itself is host-routed (like the `swarm` and `gsd-core`
kinds of `subagent_runner.py`): a sync agent runs `pending`, pushes the entries
to Substrate memory, then `ack --through <last seq>`; recalled memories come
back through `ingest`. No leg of this is simulated as live.

## `session_steer.py` — what to do next, and why

`steer` is a pure function of a plan, the observed results, an optional breaker
state, human overrides and a policy (`max_retries` 1, `halt_failure_ratio`
0.5, `min_settled` 4). It returns a versioned decision per unit with reason
codes, rationale, evidence and ranked alternatives, plus a session verdict.

| Observation | Decision |
| --- | --- |
| verified | `accept` |
| failed, attempts ≤ `max_retries` | `retry` on a fresh worker (never the one that failed; least loaded) with the failure report |
| failed beyond the budget | `escalate` (HITL) with up to three ranked, bindable alternative subcommands; nothing re-routes itself |
| parked | `escalate`; a human `pin` resolves it |
| pending, predecessor of the same subcommand unsettled (an exhausted unit still holds its run slot) | `hold` (`same-tool-predecessor`) |
| pending, no free worker slot | `hold` (`pool-full`) |
| pending in a stack, an earlier step has not passed | `hold` (`gate-pending` / `gate-failed`) |

Session verdicts and exit codes: `continue`/`done` 0, `await-human` 1, `halt` 3.
The pool halts when `min_settled` units settled and the share of exhausted
ones reaches the ratio; an open stack breaker halts too. Overrides are
human-supplied and win over scoring, never over hard constraints: `retry`
beyond the budget, `skip`, `accept` (keeps both the failed result and the
human verdict), `pin` (validated against the registry), `halt`, `resume`
(clears a failure-ratio halt; with an open breaker it is `refused`).

**What a retry is.** A refused join leaves the run record untouched and the
tool's run slot held, so a retry is a fresh worker redoing the unit from the
SAME brief plus the failure report (`memory_fabric.py brief --tool T
--workbook P`), followed by a re-join: only the refused unit's predicate
re-runs; done units are final. `from-stack --stack ID --scope S --now TS`
applies the same rules to a workflow stack (sequential gates, the breaker view
from `.gsd/workflow-stacks/`); a step that declares `lanes` becomes several
units of one wave on different workers (see `WORKFLOW-STACKS.md`). `--record` mirrors decisions into the fabric
(`kind: decision`, structured record in `data`); `explain` reads them back.

## Limits

* The planner binds only tools with steps-playbook legs (the 19 with exactly
  one or more `/playbooks/` legs); the other registry tools park with their
  reason. Giving more tools legs is an owner data change.
* Selection is rule-based and replayable; a model ranker would be an optional
  seam behind HITL, not a default.
* Fabric entries are bounded: 2000 characters of text, 1500 bytes of `data`,
  20 evidence refs, 10 000 entries and 4 MiB per scope.
