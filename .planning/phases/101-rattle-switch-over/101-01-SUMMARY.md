# Phase 101: Switch callers to gsd (Core Continuum / Rust / Rattle programme, Wave 5)

Ran 2027-01-03 (AEDT) in a scratch clone under /data at origin/main 7cd739a
(herdr workspace b23-rattle). The switch data's `measured_at` is UTC:
2027-01-02T17:09Z, the same run in estate-local time. Question: do the registry's entry points
run the Rust binary where it is built and measured faster, with Python
kept as the fallback everywhere else?

## What landed

- **Registry bindings.** Every one of the 37 ported code entry points
  in `omp-plugin/registry/tools.json` gained an optional `gsd` field
  naming its subcommand (each port's subcommand equals its tool name).
  `tool_registry.py` validates the field: code entry points only, must
  name a known subcommand, must equal the tool's own name.
- **Resolver.** `tool_registry.py --resolve NAME` (and
  `resolve_entry_point`) returns the gsd invocation only when the
  binding exists, the host is Linux x86_64, a binary is present
  (`$GSD_BIN` — honoured only for a file actually named `gsd` — or the
  checkout's `rust/target/release/gsd`), the switch record says the
  port is switched, the current host is the host the switch record was
  measured on (its `host.hostname`; timings are per-host evidence),
  and the caller's arguments carry no Python-only flag for the tool
  (`--self-test` for every port; planning-health
  `--write-consolidation-map`; workbook-select `--log`; sync-ledger
  `--confirm-live`). Every other case resolves to
  `python3 <script>` — the pre-101 behaviour. A malformed switch file
  makes the CLI exit 1 with a message, never a traceback.
- **Measured timings.** `omp-plugin/registry/gsd-switch.json` records,
  per port, the median `--help` wall time of the Python script and of
  the binary on the measuring host (baremetal-jxyc; 7 runs after a
  warm-up, plus real no-arg probes for planning-stats /
  progress-report / codebase-inventory), the commit the timings were
  measured at (`measured_commit`: 7cd739a), and the parity reference:
  equivalence is gated by the parity corpus (296 tests OK on Python
  3.12 at that commit), while the timings measure the per-invocation
  startup delta that dominates these short-lived CLI tools. All 37
  ports measured faster in Rust (Python 243.7–476.0 ms, gsd
  3.4–7.4 ms), so all 37 are `switched: true` — on the measuring host.
  A port that is not faster is not switched: the test suite pins that
  invariant.
- **Install step.** `install.sh` builds the release binary on Linux
  x86_64 when cargo is available (PATH or `~/.cargo/bin`), and warns
  and continues otherwise — a host without the binary keeps the Python
  path, by the resolver's rule.
- **Docs.** `rust/README.md` records the switch, the resolution rule,
  and the known Python-only surfaces the entry-point switch does not
  cover (`--self-test` everywhere; planning-health
  `--write-consolidation-map`; workbook-select `--log`; sync-ledger
  `apply --confirm-live --client`; review-gate's two opt-in Substrate
  steps).

## Verification

- `tests/test_gsd_switch.py` (new, 21 test methods): binding
  validation, binary `--help` surface cross-check, the resolution
  matrix (switched / unswitched / non-x86_64 / binary absent /
  host-mismatched switch data / Python-only arguments / `GSD_BIN`
  naming rules), switch-record well-formedness (a switched port must
  show gsd faster than Python), the malformed-switch CLI behaviour,
  and the whole-suite fallback with no binary present. All pass.
- `tool_registry.py --self-test`: 38 checks OK. `catalog_lint.py`:
  registry in sync (79 tools) with the new field present.
- Full parity corpus at this head: Python 3.12 — **296 tests, exit 0**
  (test_rust_parity + test_rattle_parity + test_kernel_parity).
  Python 3.14 — only the phase-102 declared version classes (19) plus
  the PR #350-recorded twin-tree collision (1); no new class.
- Consumer battery for the 19 Core run-state consumers of the W1
  census: 681 tests green (test_continuum_adapter 29/29 standalone);
  connector `core_self_test` OK (29 checks); lifecycle FSM self-test
  OK including live drift. The 15 review-state consumers read the
  adapter's state vocabulary unchanged (claude-ultrathink
  `review-node.ts` PHASES is exactly the adapter's target set); the 3
  external consumers are discharged at the wave landing.
- Wave-5 live proofs (programme record, `w5/` folder): the continuum
  conformance + proof scenario passes 30/30 against the live ledger
  and flow, and the five-node workflow idempotency proof passes 5/5 —
  a full re-run creates no duplicate phases, transitions, or records.

## Also in this change

`continuum_bridge.mjs` no longer hard-codes the retired Databend
address 127.0.0.1:18000 (connection refused on this host — it broke
every mirror step's ledger write path). The endpoint is now
`CONTINUUM_DATABEND_HOST` / `CONTINUUM_DATABEND_PORT`, defaulting to
127.0.0.1:8000, the canonical Nomad `cosmo-databend` HTTP endpoint;
the two values are validated (hostname shape, port range) before
they are interpolated into the DSN. Any environment still pointing
at the old port must set the env vars — the old address answers
nothing on this estate.

## Review round 1 (PR #352) — dispositions

F-1 (switch evidence was host-blind): the resolver now binds the
switch to the measuring host (`host.hostname` in the switch data).
F-2 (timings alone justified the switch): the record now carries the
parity-corpus reference and states what the timings do and do not
measure. F-3 (bridge endpoint change + unvalidated env): validation
added, above. F-4 (record consistency): `measured_commit` added;
the UTC/AEDT basis stated at the top of this summary. F-5 (Python-only
flags reached the binary): argument-aware resolution, above. F-6
(malformed switch file traceback): CLI exits 1 with a message, plus a
test. F-7 (`GSD_BIN` trusted blindly): honoured only for a file named
`gsd`. F-8 (test count): corrected above (21 methods).

## Review round 2 (PR #352) — dispositions

F-6 closed by the reviewer. F-9 (the resolver must depend on the
equivalence evidence, not just cite it): `resolve_entry_point` now
honours `switched` only when the switch record carries `parity` and
`measured_commit` — a record without them switches nothing, pinned
by tests. F-10 (protection only when args are passed; `--flag=value`
forms bypassed it): argument matching now accepts the `=` form, and
unknown arguments are conservative — `args=None` (the `--resolve`
default when `--resolve-args` is absent) resolves to Python, since
every port has a Python-only surface. F-11 (bridge default change
fails silently for legacy environments): the bridge probes the
legacy 18000 endpoint once after a failure when neither env var is
set, switches to it, and warns on stderr. F-12 (count): 21 methods,
recounted from the file. F-4: the record also carries
`measured_at_local` (2027-01-03 AEDT) beside the UTC stamp.

## Open question carried from phase 102, dispositioned

Whether the Rust engine should grow the runner's continuum mirror:
the `runner` tool is not one of the 37 registry code entry points, so
this switch does not touch it. The runner stays Python; its mirror is
live behaviour the Rust twin does not have. Growing it is a separate
phase's decision, not a switch-over gap.
