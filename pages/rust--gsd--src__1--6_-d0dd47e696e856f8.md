<!-- openwiki:v1 {"module":"rust/gsd/src (1/6)","sourcesHash":"ab768a1c129ffae7a3b67cd96dc86d2b119611ef2bfee8d504102adfb6dc3ea9","sourceSha":"3272e97df103c9e6509f45168f1078a2166f213a","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/argparse.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/capture_queue.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/core_contract.rs","rust/gsd/src/cursor_brief.rs"]} -->
# rust/gsd/src (1/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` ports Python utility scripts to Rust `gsd` subcommands while emulating Python argument parsing, text handling, JSON output, and exit codes.

## Interface

- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, and `rust/gsd/src/codebase_inventory.rs` each export `run(arguments) -> ExitCode`; they use the flat parser in `rust/gsd/src/args.rs`.
- `rust/gsd/src/capture_queue.rs` and `rust/gsd/src/cursor_brief.rs` also export `run`, but use the subcommand-capable `Parser` in `rust/gsd/src/argparse.rs`.
- `rust/gsd/src/args.rs` exports `Spec`, `Parsed`, `parse`, `parse_checked`, `parse_words`, `split_attached`, `is_value`, output helpers `print`, `print_bytes`, `help`, and `warn`, and exit-code constants `FAILED = 1` and `USAGE = 2`.
- `rust/gsd/src/argparse.rs` exposes crate-internal `Argument`, `Parser`, `Takes`, `Given`, and `Stop`; `capture_queue.rs` and `cursor_brief.rs` call `Parser::parse`.
- `rust/gsd/src/core_contract.rs` exposes crate-internal `scrub`, `substitute`, and `private_key`; `cursor_brief.rs` calls all three.
- `rust/gsd/src/codebase_inventory.rs` exposes crate-internal `extension`, which `bench_claim_check.rs` uses to recognize `.json` claims files.

## Contracts

- Parsing defers unknown arguments so a later `-h`/`--help` can still win; value-taking options reject missing values, flags reject attached values, and typed, choice, required, and mutually exclusive constraints are checked in `rust/gsd/src/argparse.rs` and `rust/gsd/src/args.rs`.
- `rust/gsd/src/ai_spec_check.rs` emits `spec_present`, nine canonical `sections`, and `claims`. Missing or unreadable spec input yields exit 1; usage errors and unreadable eval reviews yield exit 2. Claims are `unchecked` without a review, otherwise `missing`, `implemented-unproven`, or `implemented-and-evidenced` only when a review finding names an existing file under the repo root.
- `rust/gsd/src/bench_claim_check.rs` returns exit 1 when any claim is `unproven`; evidence counts only when its resolved path stays under `--root` and is a file. Empty or malformed claim sets are usage errors.
- `rust/gsd/src/capture_queue.rs` treats the store as append-only JSONL: the last record per `id` wins, `add` allocates the next `S-<​number>` id, and only `open` records can be promoted or closed. Writes hold an exclusive `flock` on `<​store>.lock`.
- `rust/gsd/src/cli_agent_lint.rs` examines captured help text from `--input`, `--help-file`, or stdin; blocker findings produce exit 1 and input errors exit 2.
- `rust/gsd/src/codebase_inventory.rs` skips `.git` directories, does not descend into submodule directories or directory symlinks, and reports findings such as `broken_symlink`, `symlink_escaping_root`, `symlink_loop`, `unreadable_dir`, and `unsupported_file_type`; any finding makes the exit code 1.
- `rust/gsd/src/core_contract.rs` repeatedly applies seven secret patterns plus a bearer-token pattern until stable, for at most ten passes, returning `[redacted:unstable]` if still changing.
- `rust/gsd/src/cursor_brief.rs` refuses plans over 1 MiB, symlinked plan/output path components, and plans resolving outside the phase directory. It redacts secrets before dropping instruction-like lines, writes `.gsd/cursor-brief/phase-<​NN>.md`, returns exit 1 when no plan exists, 2 for usage/path errors, and 3 when the brief is written without a Cursor surface.

## Connections

These files depend on crate-internal `crate::files`, `crate::pyjson`, `crate::pytext`, `crate::pyint`, and `crate::roadmap`, on `regex`, and on Unix byte-path APIs. `rust/gsd/src/codebase_inventory.rs` also uses `gsd_run::pyfmt` for Python-style path representations. All command modules depend on `rust/gsd/src/args.rs` for output and exit-code conventions.

## Review notes

Check Python-parity edge cases in regexes, Unicode case handling, surrogate/code-point conversion, and negative-number or attached-value argument parsing. Verify exit-code mapping for every `Stop`/`Failed` variant, sorted output ordering, symlink containment before file access, and that `capture_queue.rs` locking covers the full read-modify-append sequence.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/ai_spec_check.rs`
- `rust/gsd/src/argparse.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/capture_queue.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/core_contract.rs`
- `rust/gsd/src/cursor_brief.rs`
