# Rust port of the Core

The Core is being ported from Python to Rust, one engine at a time, with the Python implementation as the
reference until a part is switched over.

## Ported: the run engine (`gsd-run`)

`gsd-run transition | resume | status` behaves as the same subcommands of `omp-plugin/scripts/runner.py`:
same records under `.gsd/` byte for byte, same messages, same exit codes. Its decisions (`src/kernel.rs`)
mirror the proven Rattle kernel in [`rattle/`](../rattle/README.md).

Both hold the record's `<run_id>.lock` flock while they move a run, and both write secret-shaped values in
notes and verdicts as `[REDACTED]`, except a check's artefact path.
Without `--registry`, `gsd-run` uses the registry of the checkout whose
`rust/target/` its binary sits under.

```sh
cargo build --release
./target/release/gsd-run --repo . status --run run-...
```

`tests/test_kernel_parity.py` runs both implementations on copies of the same state for every move and a
range of verdicts, and compares exit codes, output and records.

## Ported: subcommands (`gsd`)

`gsd ai-spec-check`, `bench-claim-check`, `blast-radius-scan`, `capture-queue`, `cli-agent-lint`, `codebase-inventory`, `cursor-brief`, `docs-ingest-inventory`,
`cursor-sdk-scan`, `dispatch-events`, `fanout-dispatch`, `graphify-lite`, `handoff-packet`, `harness-drift`, `lifecycle-next`, `marketplace-inventory`, `merge-conflict-scan`, `milestone-close-check`, `new-plugin-pr-check`, `nyquist-gap-audit`, `orchestrate-plan-check`, `plan-import-check`, `planning-health`, `planning-stats`, `pr-tidy-check`, `progress-report`, `pstack-docs-check`, `ralph-milestone`, `review-gate`, `runner`, `skill-chains`, `sync-ledger`, `thread-store`, `verification-map-check`, `work-digest`, `workbook-select`, `workbook-sync`, `workflow-forensics` and `workflow-stack` behave as the scripts of the same names
(`suite_route.py` for `workbook-select`) in `omp-plugin/scripts`: the same standard output byte for byte and the same exit codes. Their `--help` and error messages, on either stream, are worded differently,
and `--self-test` exists only in the Python scripts, as do `--write-consolidation-map` of `planning-health`, `--log` of `workbook-select` and `apply --confirm-live --client` of `sync-ledger`. The two opt-in Substrate steps of `review-gate` are only in its script too. The resolver below knows these surfaces: a caller whose arguments carry one of them resolves to the Python script even on a switched port.

## Switched over: the registry resolves to `gsd` (phase 101)

Every registry code entry point carries a `gsd` binding (its own name), and `tool_registry.py --resolve <tool>` reports the command a caller runs: the `gsd` port where all of these hold — the switch data in `omp-plugin/registry/gsd-switch.json` records the port measured faster than the script on the host named in that file (a switch decision binds to the host it was measured on; another host falls back until it has its own timings), a `gsd` binary is present (the checkout's `rust/target/release/gsd`, or `$GSD_BIN` naming a file actually called `gsd`), the platform is x86-64 Linux, and the caller's arguments carry no Python-only flag for the tool — and the Python script everywhere else. Python stays as the fallback: with no binary, no switch data, or another platform, every caller runs the scripts exactly as before, and the test suite passes with and without the binary present. `omp-plugin/scripts/install.sh` builds the binary on x86-64 Linux when cargo is available (fail-soft: a skipped build changes nothing). The timings and the per-port switch decisions are published in the switch data file and the phase 101 record.

Where Python versions differ, `gsd` follows 3.11 and 3.12, which fail on a root that is a loop of links or
on a tree they aren't allowed to look into, where newer versions may report without it.

```sh
cargo build --release
./target/release/gsd harness-drift --repo ..
```

`tests/test_rattle_parity.py` (`GSD_TOOLS=rust/target/release/gsd`) and `tests/test_rust_parity.py`
(`GSD_RUST=...`) run both on the same trees, in CI too.

## Not yet ported

- `dispatch` (tool selection and routing), the flow and gate scripts, `core_app`.
- The other `/gsd-poteto` subcommands (v23 phases 95 to 101).
- Registry validation: `gsd-run` reads `omp-plugin/registry/tools.json` but does not validate it
  (`tool_registry.py` does, in CI).
- Numbers in a verdict keep the text they were written with (`1.50` stays `1.50`, where Python writes `1.5`).
- Messages that quote an unassigned Unicode code point (other than a noncharacter) print it raw, where
  Python escapes it.
