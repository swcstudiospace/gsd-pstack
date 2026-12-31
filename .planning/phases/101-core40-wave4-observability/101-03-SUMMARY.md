# 101-03 — Core 40 Wave 4: verdict provenance graph + loop-health scoring (F28, F39)

New stdlib-only module provenance_graph.py (read-only; builds on run_graph F21 and lifecycle_events F31):

- F28: chain() walks a run end to end — selection, transitions, lifecycle-bus events (hash chain verified via lifecycle_events.verify_chain), verdict, checks, evidence digests resolved — and reports end_to_end only when every carried link verifies. chain_for_ref() finds chains whose records mention a reference such as a PR number/URL.
- F39: loop_health() computes deterministic 0-100 loop-health scores per tool and pooled over the store from recorded runs only (completion/failure/stall rates; formula in the module docstring). substrate_health.py only asks Substrate for halt advice — it computes no scores over recorded loops — verified partial/gap.

Verification: self-test 7 checks OK (chain end to end, hash chain verifies, PR reference finds its chain, clean loop scores 100, stalled loop score drops); tests/test_provenance_graph.py OK; live exercise on a copied real .gsd store: chain for run-20261230T233354Z-02530184 end_to_end=true (selection, 4 transitions, verdict, 3 evidence links); loop-health computed per tool (docs-verify 100.0, ci-ship 0.0, workbook-select 0.0) plus pooled overall. Live store never written.
