# Phase 38 — Dispatch trace + join hardening: CONTEXT

## Goal
Show which subcommand and workbook each fan-out worker was bound to; make `fanout_dispatch join` idempotent and forward-only.

## Decisions (owner HITL, 2026-12-16)
- Fan-out failure is collect-all across subagents; workbook chains inside one subcommand stay fail-fast.
- Silent fallback / prefix matching: warn-then-error (`runner._first_token_hit` is exact-name only; no prefix matching exists).
- Merge gate: Muse/ultrathink-ship 5/5 review + green `foundation` CI.
- Assumed defaults (non-blocking, unanswered): local JSONL event log for Omp if no telemetry source exists; Linear authoritative over Notion.

## Artifacts
- `omp-plugin/scripts/dispatch_trace.py` (json/html/tui, `--self-test`) + `tests/test_dispatch_trace.py`
- `omp-plugin/scripts/fanout_dispatch.py`: terminal-run short-circuit, forward-only `_PATH_TO_VERIFYING`
- `tests/test_fanout_dispatch.py`: idempotent re-join, failed-terminal refusal, verifying-no-regress
- `.github/workflows/ci.yml`: `dispatch_trace.py --self-test` step

## Verification (run 2026-12-16, python 3.12.3)
- `python3 -m unittest tests.test_dispatch_trace tests.test_fanout_dispatch`: Ran 43 tests, OK
- `dispatch_trace.py --self-test`, `fanout_dispatch.py --self-test`: all PASS
- `catalog_lint.py --repo .`: OK (78 tools, 33 suite-linked); `tool_registry.py`: OK

## Not found
No Omp UI framework or telemetry module under `omp-plugin/`; phase 39 is blocked on discovery + event-schema HITL.
