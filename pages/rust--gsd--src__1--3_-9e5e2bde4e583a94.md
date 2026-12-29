<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"06f4591826f86dd0a24541e2ea09a184ddce871ee710f68da715860f1c57f623","sourceSha":"cec03814a2151ab30457b6ecf853f163bb169e61","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains Rust ports of Python `gsd` subcommands, a common command-line parser and path helper, and the binary entry point that dispatches to them.

## Interface

- `rust/gsd/src/main.rs` exports no items; its `main()` matches the first argument byte-for-byte against 13 subcommand names and calls that module's `run(rest)`, calls `args::help(HELP)` for `-h`/`--help`, calls `args::usage_error` for anything else, and warns with exit `USAGE` when no argument is given.
- `rust/gsd/src/lib.rs` declares the public modules `args`, `bench_claim_check`, `cli_agent_lint`, `codebase_inventory`, `cursor_sdk_scan`, `docs_ingest_inventory`, `files`, `harness_drift`, `marketplace_inventory`, `milestone_close_check`, `new_plugin_pr_check`, `nyquist_gap_audit`, `progress_report`, `pstack_docs_check`, `pyjson`, `pytext`, and `verification_map_check`, plus private `pyregex` and `roadmap`; only the files shown here are described.
- `rust/gsd/src/args.rs` exports constants `FAILED = 1` and `USAGE = 2`, functions `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `parse`, `is_value`, and `split_attached`, and types `Spec`, `Parsed`, and `Unusable`. Every shown subcommand calls `args::parse` with its own `SPEC`, then `args::help`, `args::usage_error`, `args::print` or `print_bytes`, and `args::warn`.
- Each shown subcommand in `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs` exports one `pub fn run(arguments: &[&[u8]]) -> ExitCode`, called only from `main.rs`.
- `rust/gsd/src/files.rs` exports crate-internal `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, and `stat`, and public `resolve`, `is_dir`, `is_file`, and `walk`. `rust/gsd/src/codebase_inventory.rs` also exports crate-internal `extension`, used by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts

- `args::parse` accepts only exact option spellings from the given `Spec`, supports `name=value` and attached one-letter forms via `split_attached`, returns `Parsed::Help` for `--help` or any argument starting `-h` not followed by `=`, defers the first unknown argument so a later `--help` still wins, treats everything after `--` as operand material, allows at most one operand, and returns `Err(("expected one argument" | "takes no value" | "unrecognized argument", argument))` otherwise. Repeated options are kept in order in `Parsed::Values`; callers that use `rev().find(...)` therefore take the last occurrence.
- `args::print` and `print_bytes` return `SUCCESS` only after write and flush both succeed, else `FAILED`; `warn` ignores its own write result. `printable` replaces every ASCII control byte with `?` before lossy UTF-8 conversion. `usage_error` formats the offending argument through `printable` and returns `USAGE`.
- `files::resolve` walks path components itself, expands symlink targets of any chain length, and returns `Err(resolved)` only when final metadata reports `ELOOP` (40). `files::stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `Ok(None)` and every other error to `Err((path, error))`; `is_dir` and `is_file` propagate the failing path. `files::walk` lists symlinks to directories without descending into them and silently skips directories it cannot open, but returns `Err(directory)` if an entry read fails.
- `bench_claim_check::check` exits `USAGE` for missing or empty `--claims`/`--root`, a non-directory root, a missing claims file, an empty claims list, malformed JSON, or wrong JSON shapes, and `FAILED` for overly deep JSON or filesystem lookup errors; a claim counts as evidenced only when its encoded evidence path resolves to a file whose resolved path starts with the resolved root. Exit is `FAILED` when the report prints and at least one claim is unproven.
- `cli_agent_lint::run` collects every `--input` value before every `--help-file` value regardless of command-line order, errors `USAGE` on unreadable or non-UTF-8 files, empty non-JSON input, invalid JSON specs, or a terminal stdin with no files, and `FAILED` only for overly deep JSON; all five `RULES` report as `warning` when unmatched, and only an unmatched interactive-default pattern reports as `blocker`, which drives exit `FAILED`.
- `codebase_inventory::run` uses only the last given value as `--root`, exits `USAGE` when it is empty or not a directory, `FAILED` when a path cannot be looked at, and `FAILED` after a successful print when findings are non-empty. Its walk skips `.git` directories, records directories containing a `.git` file as submodules without descending, and records symlink, unreadable, and unsupported-type findings instead of following them.
- `cursor_sdk_scan::run` takes `--input` over `--root` over stdin, exits `USAGE` on missing roots, unreadable or malformed inputs, and wrong JSON shapes, `FAILED` on overly deep JSON or an unencodable report path, and otherwise returns the result of printing the report regardless of finding count. Sources are scanned only when the path suffix is `.ts`, `.js`, or `.mjs` (case-insensitive on the suffix) and an SDK import match starts on text that `mask` did not blank.
- `docs_ingest_inventory::run` treats every given value as a `--root`, exits `USAGE` when there are no roots, a root does not exist, or no documents are found, and `FAILED` after printing when any link is broken or any file unreadable. A relative link is broken only when it is non-empty, not anchor-only, not scheme-qualified, and its percent-decoded, fragment- and query-stripped target does not exist under the document directory or, for absolute targets, under the root.
- `harness_drift::report` returns only the print result or `FAILED` on an unreadable path; differing inventories are reported in the JSON and never change the exit code. Empty option values fall back to defaults relative to the resolved `--repo` (default `.`).

## Connections

- All shown subcommands depend on `crate::args` for parsing and output, `crate::pyjson` for JSON reading and writing, `crate::pytext` for code-point (`Vec<​u32>`) text handling, and `crate::files` for path semantics; `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory` additionally depend on `codebase_inventory::extension`.
- `bench_claim_check`, `cli_agent_lint`, and `cursor_sdk_scan` read stdin when no file input is given and stdin is not a terminal; `cursor_sdk_scan` and `docs_ingest_inventory` also read directory trees from the filesystem, skipping `.git` and, for `cursor_sdk_scan`, `node_modules`.
- External crates used in the shown files are `regex` (all pattern matching), `sha2` (`codebase_inventory` does not use it; `docs_ingest_inventory` and `harness_drift` do), and `gsd_run::pyfmt` in `codebase_inventory` only. All path handling assumes Unix byte-oriented `OsStr` via `std::os::unix::ffi`.

## Review notes

- Check any change to `args::parse`, `is_value`, or `files::pure`/`join`/`resolve` against the embedded tests, which encode operand placement around `--`, negative-number and spaced values, exactly-two-slash roots, long symlink chains, and loop detection; these helpers are shared by every subcommand.
- Check that exit-code changes preserve the split between `USAGE` (bad input), `FAILED` (lookup failure or findings, depending on the command), and print-failure `FAILED`, and that successful printing is required before a findings-based `FAILED` is returned.
- Check text handling for lone surrogates and non-UTF-8 names: several modules carry strings as `Vec<​u32>` code points and convert through `pytext::decode`/`encode`, and `cursor_sdk_scan::mask` must preserve byte length and newline positions so masked offsets index the original text.
- Check ordering assumptions: reports sort by code-point vectors or `BTreeMap`/`BTreeSet`, `cli_agent_lint` findings are keyed by rule id, and `codebase_inventory` visits directories in reverse-pushed sorted order; a change to traversal order changes output order.
- Check symlink behaviour in `codebase_inventory` and `docs_ingest_inventory` separately from `files::resolve`, since each layer adds its own escaping-root, ancestor-loop, broken-link, and deduplication decisions.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/cursor_sdk_scan.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
