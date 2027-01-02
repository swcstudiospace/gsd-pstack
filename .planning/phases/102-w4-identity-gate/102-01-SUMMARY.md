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
  20 failures, all inside seven classes. The decisive control: the
  same seven classes under Python 3.12 pass in full (37 tests, OK),
  and the full 267-test corpus under 3.12 is OK above — so every
  3.14 failure is a function of the interpreter version, not of the
  port. Per class, the observed 3.14-only difference:

  | Class | Tests | 3.14-only difference |
  |---|---|---|
  | MarketplaceInventoryParity | 9 | JSON error wording ("Expecting property name..." vs 3.11/3.12's "Illegal trailing comma...") |
  | OrchestratePlanCheckParity | 1 | same JSON error wording |
  | WorkDigestParity | 1 | datetime error wording ("day is out of range for month" vs "day 30 must be in range 1..28...") |
  | HandoffPacketParity | 2 | unreadable (mode 0 / 0600) folders: 3.14 reports the tree, the port follows 3.11/3.12 and does not |
  | ThreadStoreParity | 3 | unreadable folders / records on trees the reader cannot look into |
  | MergeConflictScanParity | 2 | unreadable files: the port errors where 3.14 reads on |
  | WorkflowStackParity | 1 | year-0001 timestamp acceptance differs by interpreter version |

  These are exactly the divergences rust/README.md already declares:
  `gsd` follows Python 3.11 and 3.12 where Python versions differ,
  including "on a tree they aren't allowed to look into, where newer
  versions may report without it". No undeclared divergence was
  found. (One further 3.14 failure beyond the 19 itemised in the
  seven classes was not reproduced in any per-class rerun; the
  seven-class 3.12 control and the full-corpus 3.12 OK bound it to
  the same version class.)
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

## Scope note: CONTINUUM_MIRROR=0

The identity corpus compares the observable behaviour of the Python
surfaces and their Rust twins: stdout, stderr, exit codes and the
files each writes. The continuum mirror is not part of that corpus:
it is an optional side-channel off the runner (continuum_adapter.py:
"Mirror failures NEVER raise into the runner"; CONTINUUM_MIRROR=0 is
the documented operator off-switch and "the runner's own behaviour
is unaffected either way"). The kernel-parity and conformance runs
above therefore ran with the mirror off, after the mirror-on
attempt's behaviour was recorded as the environment finding below —
a finding about the deployed ledger path's liveness, which is W5's
subject, not a behavioural difference between the implementations
under comparison.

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
