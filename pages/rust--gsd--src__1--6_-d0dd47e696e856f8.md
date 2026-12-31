<!-- openwiki:v1 {"module":"rust/gsd/src (1/6)","sourcesHash":"3c5f2e6d1a2f3951af6d52ead25019528f76bc581c78541a55237e511ee4f175","sourceSha":"68d0913474160b075acb7ca403db83e50436c810","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/argparse.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/capture_queue.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs"]} -->
# rust/gsd/src (1/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements several `gsd` subcommands that parse command lines in an `argparse`-compatible way, inspect files or text without executing target programs, and emit JSON or JSONL results with script-compatible exit codes.

## Interface

- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`. The caller of these entry points is not in the given source.
- `rust/gsd/src/capture_queue.rs` exports `pub fn run(arguments: &[&[u8]]) -> ExitCode` and implements `add`, `list`, `promote`, and `close` through `argparse::Parser`.
- `rust/gsd/src/args.rs` exports `FAILED`, `USAGE`, `Spec`, `Parsed`, `parse`, `parse_checked`, `parse_words`, `help`, `print`, `print_bytes`, `warn`, `printable`, and `usage_error`; the flat subcommands call these for parsing, output, and errors.
- `rust/gsd/src/argparse.rs` is `pub(crate)` and provides `Parser`, `Argument`, `Takes`, `Given`, and `Stop` for parsers with subcommands, choices, typed values, required arguments, and one mutually exclusive group; `rust/gsd/src/capture_queue.rs` calls it.
- `rust/gsd/src/codebase_inventory.rs` exports `pub(crate) fn extension`, which `rust/gsd/src/bench_claim_check.rs` and `rust/gsd/src/cursor_sdk_scan.rs` call to classify file names.

## Contracts

- Shared failure mapping is explicit: `args::USAGE` is `2`, `args::FAILED` is `1`, and successful printing is `ExitCode::SUCCESS`. Usage/refusal paths format errors through `args::warn` or `args::usage_error`; `args::printable` replaces ASCII control bytes with `?` in messages.
- `rust/gsd/src/args.rs` defers unknown arguments until the end so a later `-h`/`--help` can win, treats `-h` with attached non-`=` text as help, and rejects attached values for flags with `takes no value`. `rust/gsd/src/argparse.rs` instead returns `Stop::Help` or `Stop::Refused` immediately as its `parse_known` logic encounters them.
- `rust/gsd/src/ai_spec_check.rs` recognizes nine canonical sections by normalized heading containment, treats a section as present only when its body has a non-heading nonblank line, extracts evaluation claims from the first table or from bullets, and assigns `unchecked`, `missing`, `implemented-unproven`, or `implemented-and-evidenced`; the last requires a `covered` review row whose finding names a file whose resolved path remains under the resolved root.
- `rust/gsd/src/bench_claim_check.rs` marks a claim `evidenced` only when its evidence path resolves under the resolved root and `files::is_file` succeeds; empty claim sets, missing required options, a non-directory root, and a missing claims file are usage errors.
- `rust/gsd/src/capture_queue.rs` loads every JSONL record, folds to the last record per `id`, orders ids by prefix then trailing numeric value, allocates the next `S-` id from the largest existing numeric suffix, and rejects blank text, blank promote/close values, unknown ids, and changes to records whose status is not `open`.
- `rust/gsd/src/cli_agent_lint.rs` aggregates findings by rule id across targets, returns failure only when at least one blocker is present, and treats missing rule matches other than the interactive-default rule as warnings.
- `rust/gsd/src/codebase_inventory.rs` skips directories named `.git`, records directories containing a `.git` file as submodules without descending into them, and reports findings such as `unreadable_dir`, `unreadable_file`, `unsupported_file_type`, `broken_symlink`, `symlink_escaping_root`, and `symlink_loop`; any finding makes the command fail after printing.
- `rust/gsd/src/cursor_sdk_scan.rs` scans only sources whose path has a `.ts`, `.js`, or `.mjs` suffix and whose unmasked text imports `@​cursor/sdk`; findings are sorted by file, line, id, summary, and severity.

## Connections

- Most subcommands depend on `crate::args`, `crate::files`, `crate::pyjson`, and `crate::pytext`. `rust/gsd/src/capture_queue.rs` additionally depends on `crate::argparse` and `crate::pyint`. `rust/gsd/src/codebase_inventory.rs` also depends on `gsd_run::pyfmt`.
- `rust/gsd/src/ai_spec_check.rs`, `rust/gsd/src/bench_claim_check.rs`, and `rust/gsd/src/cursor_sdk_scan.rs` represent Python-style strings as `Vec<​u32>` code points in places where JSON input or file names may contain lone surrogates, and encode back to bytes only where the code explicitly does so.
- Several modules use fixed `regex` patterns compiled through local `pattern` helpers or `LazyLock`; `rust/gsd/src/cursor_sdk_scan.rs` pairs regex matching with a byte-length-preserving mask that blanks strings and comments while keeping `${...}` template code searchable.

## Review notes

- Check exit-code precedence when output printing, missing input, blockers, findings, or `spec_present == false` coincide; several `run` functions return the print result unless a separate condition converts success into `args::FAILED`.
- Check byte-index versus code-point handling around `pytext::decode`, `pytext::encode`, surrogate filtering, `strip_points`, and locale-dependent output encoding, especially for file names and JSON strings.
- Check path containment after resolution, not before: `evidence`, `backed`, symlink handling, and store/root joining all depend on `files::resolve`, `files::join`, `files::pure`, and `strip_prefix` behavior.
- In `rust/gsd/src/capture_queue.rs`, check that `lock`'s returned `File` stays alive for the whole read-modify-append sequence in `add` and `change`, and that append-only history still folds to the intended latest record.
- In parsing changes, check negative numbers, attached `=` values, short-option clusters, `--`, abbreviations, subcommand positionals, and the different help/unknown-argument ordering between `rust/gsd/src/args.rs` and `rust/gsd/src/argparse.rs`.
- In scanner changes, check Python-style word-boundary emulation, the `[iİı]` case patterns, table/bullet extraction, and the mask invariant that masked and original text have the same byte length and newline positions.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/ai_spec_check.rs`
- `rust/gsd/src/argparse.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/capture_queue.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/cursor_sdk_scan.rs`
