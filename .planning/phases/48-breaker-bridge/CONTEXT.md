# Phase 48 — Circuit breaker and Tornado bridge exposure

## Why (brief item)
"Potentially stacking workflows we already have to run together like a circuit breaker." A stack needs a breaker that opens after consecutive failing runs, fails fast while open, and probes after a cooldown. Tornado's bridge is Core's read surface; it must show stacks and breaker state.

## Breaker contract
- State file `.gsd/workflow-stacks/<id>/breaker.json` (atomic temp+fsync+os.replace; symlink refused): `{schema_version, stack, state: closed|open|half_open, consecutive_failures, opened_at, trips, closes, last_run_at, last_outcome}`.
- `check --stack ID --now TS`: pure read; effective state at `now` (`half_open` when open and cooldown elapsed); exit 0 allowed / 3 open (fail fast) / 1 error.
- `record --stack ID --results FILE --now TS`: admit/refuse, then apply a full pass or a fail-fast prefix; open at `consecutive_failures >= failure_threshold`; probe after cooldown (pass -> closed/closes+1, fail -> open/trips+1/opened_at=now); refusal while open (exit 3) writes nothing.
- No wall clock: `--now` is required and parsed strictly as UTC `YYYY-MM-DDTHH:MM:SSZ`.

## Bridge
- `core_app/bridge.py` read-only subcommands (bearer, wants_config): `stacks`, `stack-plan`, `stack-breaker`. No new writes; no subprocess.
- `HTTP-BRIDGE.md` updated; live check against the Tornado server.

## Locked scope
- Phase 48 only; phase 49 is closeout.
