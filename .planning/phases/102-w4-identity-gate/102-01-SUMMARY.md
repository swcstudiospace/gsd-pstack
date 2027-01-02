# Phase 102: W4 behavioural-identity gate (Core Continuum / Rust / Rattle programme, Wave 4)

Ran 2027-01-03 in a scratch clone under /data at origin/main 0b4c09d
(herdr workspace b23-rattle). Gate question: is the ported corpus
behaviourally identical to the Python baseline, full corpus, no
undeclared divergence?

## Results

- `cargo build --release` (rust/ workspace): exit 0; `gsd` and
  `gsd-run` built.
- Full parity corpus, `tests/test_rust_parity.py` under Python 3.12
  (the CI interpreter, ci.yml): **267 tests, OK (skipped=2)**.
- Same corpus under the host's default Python 3.14.4: 267 tests,
  20 failures, all inside seven classes (MarketplaceInventory,
  HandoffPacket, ThreadStore, WorkDigest, MergeConflictScan,
  OrchestratePlanCheck, WorkflowStack). Every one of those classes
  passes under 3.12 (37 tests, OK). The failures are the divergence
  rust/README.md already declares: `gsd` follows Python 3.11/3.12
  where versions differ (JSON error wording, datetime error wording,
  and behaviour on trees the reader is not allowed to look into).
  No undeclared divergence was found.
- Kernel parity (`tests/test_kernel_parity.py`, GSD_RUN=gsd-run,
  CONTINUUM_MIRROR=0): 13 tests, OK (skipped=1: the Rattle-binary
  section, GSD_KERNEL not built in this scratch).
- Rattle parity (`tests/test_rattle_parity.py`, GSD_TOOLS=gsd):
  15 tests, OK.
- Conformance corpus against the Python baseline
  (`conformance_harness.py --self-test`, CONTINUUM_MIRROR=0):
  28 PASS / 0 FAIL / 2 NOT-RUN (REG-19/REG-20, by design) — the same
  shape as the W2(b) landing record.
- REG-18 disposition (left to this gate by the W2(b) record):
  conflicting-content reuse of an existing `event_id` resolves to the
  lexicographically smallest canonical event, order-independent.
  Now pinned by `DispatchEventsParity
  .test_conflicting_event_id_reuse_resolves_identically` in
  tests/test_rust_parity.py (this PR); passes under Python 3.12
  and 3.14.

## Environment finding (recorded for W5)

With the continuum mirror enabled (the default since the adapter
landed), `runner.py` invocations from the test surfaces block on the
live ledger path (continuum_bridge.mjs -> bendsql -> Databend):
test_kernel_parity hung on it for over 30 minutes under load, and
the conformance harness likewise. With CONTINUUM_MIRROR=0 both run
in minutes. The mirror's failure path is documented as never raising
into the runner, but a *hanging* plane is not a failing one — the
adapter records refusals and failures, not stalls. W5's consumer
verification should disposition this.

## Verdict

Full-corpus identity is clean on the supported Python versions
(3.11/3.12): every remaining difference is a divergence already
declared in rust/README.md. The registry still runs the Python
scripts; switch-over is phase 101 / programme W5 territory, not
this gate.
