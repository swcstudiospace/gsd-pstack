# Phase 63 context: scoped memory fabric (v15)

Goal: a scoped, append-only shared log for agent handoff and results —
`omp-plugin/scripts/memory_fabric.py` (stdlib): flock-sequenced JSONL under
`.gsd/_fabric/<scope>.jsonl`, content deduped, secrets scrubbed, plus an
outbox (`pending`/`ack`) and `ingest` for host-routed Substrate transport.

## Evidence
- PR #97; module `memory_fabric.py`, tests + mutants, docs/core/WORKPOOL.md.
