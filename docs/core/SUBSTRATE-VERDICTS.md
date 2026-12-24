# Review-gate verdicts into the Substrate verdict graph (C2a)

Core consumer of Substrate 40 Phase 6 F26 (`verdict_record`). `review_gate.py` scores a PR body against the 5/5 evidence checklist. A run short of 5/5 records what it lacks in the Substrate verdict graph, so the trail crosses loops and PRs.

## Switches (off by default)

- `GSD_SUBSTRATE_VERDICTS=on` enables recording. Any other value makes no Substrate call.
- `GSD_SUBSTRATE_GRAPH_ID` (optional) names the Substrate loop graph the PR belongs to; the finding is attached to it when set.
- `SUBSTRATE_MCP_URL` and the bearer are read by `substrate_client.py`. Unconfigured or refused recording is reported, never raised.

Substrate serves `verdict_record` only when its own `SUBSTRATE_VERDICTS` flag is on.

## What is recorded

Only for a PR: the gate run needs `--live-pr` and `--repo`. A run that scores 5/5 with nothing lacking records nothing. A shortfall is one `finding`:

- `ref`: `review-gate-<owner>-<repo>-<pr>-<digest>`, the digest a hash of the sorted shortfall, so the same shortfall recorded twice is one finding and the graph treats the repeat as a no-op.
- `severity`: `medium`.
- `summary`: `review-evidence gate scored N/5:` then checklist ids (`missing:<id>`, `unchecked:<id>`) and the flags `checks:not-green` and `head:not-live`. Never PR text.
- `pr_url`, and `graph_id` when bound.

## Limits

- The gate records findings only. It does not record fixes or re-reviews, so a finding stays `open` in the graph until a later fix and re-review close it; this change does not do that yet.
- A recording failure is reported on stderr with the gate's own result unchanged, and the gate's exit code never depends on it.
- Not exercised against a live Substrate in this change.

## Fix recording (F26 completion)

Recording is no longer finding-only. Each run first records its current shortfall as today, then traces the PR's findings (`verdict_trace`) and closes what this run's evidence now answers:

- An `open` finding with at least one shortfall item no longer lacking gets a `fix` node (change = the live head SHA when known).
- Findings awaiting a verdict (status `fixed`), plus the ones just fixed, get a re-review: `resolved` when none of the finding's recorded shortfall items still lacks, else `unresolved`.
- A finding's shortfall items are read back from its recorded summary (checklist ids and gate flags only, never PR text); a summary at the size cap drops its last item as possibly truncated.
- A clean (5/5) run records no new finding but closes what it satisfies. A degraded trace keeps the finding recording and skips the cycle.

Refs are derived from the repository, PR, head and targets, so re-running the same head is a no-op in the graph.
