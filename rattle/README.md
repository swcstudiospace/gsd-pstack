# Rattle programs

## Proven run kernel

`kernel/` decides whether a run may move to a state and whether its completion verdict stands, written in
[Rattle](https://github.com/anthropics/rattle) and proven. `kernel/specs/Lib.antt` is the specification:
runner.py's transition table, its completion rule and the reply to every request line.

### What building it proves

For every input line, of any bytes and any length:

- `answer` computes exactly the reply the specification gives, never panics and terminates.
- A finished run (`done`, `blocked`, `failed`) never moves.
- A run is completed only from `verifying`, with a verdict whose leg is declared, whose result is `pass`, and
  which has at least one check, every one named and with evidence that holds.

### What it does not prove

- The facts it is given. Reading a verdict JSON (is the leg declared, does the artefact exist) happens in the
  caller; `tests/test_kernel_parity.py` checks `runner.py` and the Rust engine against the kernel on every
  move and every verdict of up to two checks.
- `cli/`, which only moves bytes from standard input to standard output.
- Rattle itself: a research preview. Its theorem covers the compiled code, not the hardware.

### Request format

One line per request: source and target state as `0`..`6` (selected, running, verifying, parked-hitl, done,
blocked, failed), `0`/`1` leg declared, `0`/`1` result is pass, then two bytes per check: `0`/`1` named, and
`c` command exited 0, `f` it did not, `a` artefact exists, `m` missing, `i` anything else. The reply is `A4`,
`A3` or `A0` (allowed, with runner.py's exit code), `R` (refused) or `?` (not a request).

## Ported subcommands (`gsd`)

`gsd/` builds one program, `gsd <subcommand>`, from the library in `tools/`. Each ported subcommand reads,
prints and exits as its Python script in `omp-plugin/scripts/` does; `tests/test_rattle_parity.py` compares
the two byte for byte. `--help` text and the wording of errors are its own, and `--self-test` stays in Python.
The Python script remains what the registry runs until the switch-over phase.

| Subcommand | Replaces |
|---|---|
| `harness-drift` | `harness_drift.py` |

The sources are in the Rust dialect (`.rs`): a bad index or an overflow aborts, and building them proves
memory safety, not behaviour. Only the run kernel above is proven correct. Rattle calls itself a research
preview that is not for production use; see its README before relying on it beyond these read-only tools.

What Rattle's standard library lacks, which the later ports depend on: JSON, regular expressions, TLS and a
way to start another program.

`toolchain/quick-build.sh` rebuilds `gsd` in seconds, without proofs, while editing.

## Build

Linux x86-64 only. Rattle's executables need x86-64-v3; on an older CPU run them under
`qemu-x86_64 -cpu max`.

```sh
toolchain/fetch-rattle.sh                      # the pinned source (toolchain/RATTLE_COMMIT)
toolchain/use-rattle.sh /path/to/rattle        # a compiler built from that commit
toolchain/test.sh                              # proves the kernel, builds it and runs its tests
bazel run //kernel:gsd_kernel.dev              # incremental proof checking while editing
```
