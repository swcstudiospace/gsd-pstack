# 101-01 — Core 40 Wave 4: run observability (F6, F8, F10)

New stdlib-only module run_observability.py (read-only over runner records):

- F6 per-run heartbeat emission: health view surfaces non-terminal runs whose heartbeat gap (last transition or lifecycle-bus checkpoint) exceeds the stall threshold as stalled, with gap seconds; totals reconcile (live + stalled + terminal == runs).
- F8 per-run cost attribution: wall seconds, transitions, verdict checks and evidence items attributed per run; attributed totals reconcile exactly against an independent raw recount (reconciled=true).
- F10 run-history query API: filters by run id, tool, status, verdict, date range and wall-time range, returning full records plus attribution.

Verification: self-test 14 checks OK; tests/test_run_observability.py OK; live exercise on a copied real .gsd store (4 runs): F8 reconciled exactly (wall 5005s, 12 transitions, 3 checks, 3 evidence), F10 query by tool returned the named run's full record, F6 health view reported gaps with reconciled totals. Live store never written.
