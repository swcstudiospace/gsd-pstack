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
  20 failures: 19 inside seven classes, plus the RunnerParity claim test accounted for separately below. The decisive control: the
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
  found.

  The 20th failure in both 3.14 full runs (itemised on the second
  run, 268 tests at the gate head) is
  `RunnerParity.test_dispatch_claim_refusal_and_release` — not a
  version difference and not a port difference: one side's record
  reads `blocked`, the other `selected`, the twin-tree key collision
  PR #350's disposition already records for this test ("fails
  identically in a Python-vs-Python control run"). It passed in
  this gate's full 3.12 run. The 3.14 accounting now closes:
  19 version-class failures + this one pre-recorded test-harness
  collision = 20.
- Kernel parity (`tests/test_kernel_parity.py`, GSD_RUN=gsd-run,
  CONTINUUM_MIRROR=0): 13 tests, OK (skipped=1: the Rattle-binary
  section, GSD_KERNEL not built in this scratch).
- Python 3.11 control (3.11.15, the CI floor interpreter): the eight
  classes above plus DispatchEventsParity — 47 tests, 45 pass. The
  two failures are both subtests of
  `DispatchEventsParity.test_usage_errors`: argparse's invalid-choice
  message quotes the choices on 3.11 (`'show', 'emit'`) where the
  port, following 3.12, does not — inside the divergence
  rust/README.md already declares for the ported subcommands
  ("Their --help and error messages, on either stream, are worded
  differently"). So byte-identity is claimed exactly for 3.12;
  on 3.11 it holds modulo that declared wording class.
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

## Why the mirror-on comparison fails on this host (mechanism)

This host is plane-equipped: the continuum kernel package exists at
the adapter's default location (~/src/wave3/continuum-kernel/package),
so `runner.py` mirrors every transition and *reports the mirror in
its output*. `gsd-run` has no mirror. Run on this host with the
mirror on, the kernel-parity comparison therefore fails (17 failures
recorded in the mirror-on run before it stalled on the ledger path):
the Python side's output carries mirror reporting the Rust side
never emits. That is the W5 adapter's designed dual-write — a
Python-only feature layered on the runner — not a difference in the
transition behaviour under comparison, and the adapter's own suite
passes here (tests/test_continuum_adapter.py: 29 tests, OK). The
repo's own parity configuration is the no-plane host: CHANGELOG
[Unreleased] records that on a host without a continuum plane
runner.py "no longer mirrors or reports the mirror, so its output
matches the Rust engine's" — which is the CI configuration, and the
configuration this gate ran (CONTINUUM_MIRROR=0 is the documented
off-switch that selects it on a plane-equipped host). Whether the
Rust engine should grow the mirror is a W5 question; it is recorded
here so W5 starts from the mechanism, not from a stall.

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
live ledger path (continuum_bridge.mjs -> bendsql -> Databend).
Precisely: the mirror-on conformance run DID complete (exit 0,
28 PASS / 0 FAIL / 2 NOT-RUN) but took most of its 1800 s timeout
window, against ~2 minutes with the mirror off; the mirror-on
kernel-parity run was still incomplete after 35 minutes
(a handful of progress markers in that window) and was stopped, against
60 s with the mirror off. The default configuration therefore
completes, but at ledger-path latency, not test-surface latency.
The mirror's failure path is documented as never raising into the
runner, but a *hanging* plane is not a failing one — the adapter
records refusals and failures, not stalls. W5's consumer
verification should disposition this.

## Verdict

Conditional, exactly as evidenced above: full-corpus identity is
clean on Python 3.12 (267/267 parity tests, kernel parity,
rattle parity, conformance corpus at its W2 shape); on Python 3.11
it holds modulo the one declared error-wording class itemised in
the 3.11 control; on the host's Python 3.14 every difference is
either that same declared class (interpreter-version wording and
unreadable-tree behaviour, 19 failures) or the pre-recorded
RunnerParity twin-tree collision (1). No undeclared behavioural
divergence between the Python surfaces and their Rust twins was
found. The registry still runs the Python scripts; switch-over
is phase 101 / programme W5 territory, not this gate.
