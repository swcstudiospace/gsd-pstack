# 101-02 — Core 40 Wave 4: OpenTelemetry tracing + SLOs (F14, F15)

New stdlib-only module otel_trace.py (read-only over runner records):

- F14: build_trace emits one OTLP/JSON-shaped trace export spanning a whole multi-tool run — one deterministic trace id, one root span, child spans per run, grandchild spans per transition and verdict check, W3C traceparent headers joining parent to child. dispatch_trace.py is a fan-out artefact trace, not OTel (no spans/traceparent) — verified gap.
- F15: slo_report scores terminal runs against a success SLO (default 0.95) and a wall-time completion SLO; burn rate above 1.0 fires the error-budget alert record.

Verification: self-test 8 checks OK (one trace id, one root, parents resolve, deterministic export; injected failed runs fire the burn alert); tests/test_otel_trace.py OK; live exercise on a copied real .gsd store: trace over 2 real runs = 1 trace id, 13 spans, traceparent 00-<trace>-<span>-01; SLO report on the real store fired the alert (burn 15.0, failure rate 0.75 over 0.05 budget). Live store never written.
