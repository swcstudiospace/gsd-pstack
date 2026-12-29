<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"ca19ebaef625be06cb2bdabf53e044eb2bd05af8aada7e914cfc87e5b4e096c9","sourceSha":"ab6a9efa50f92fa2843184cd184aee300a6d26d6","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements the `gsd` binary and several of its subcommands as Rust ports sharing argument parsing, path, text, and JSON handling.

## Interface
- `rust/gsd/src/main.rs` exports no items; its `main()` collects `args_os()` as byte slices and dispatches exact names `bench-claim-check`, `cli-agent-lint`, `codebase-inventory`, `cursor-sdk-scan`, `docs-ingest-inventory`, `harness-drift`, `marketplace-inventory`, `milestone-close-check`, `new-plugin-pr-check`, `nyquist-gap-audit`, `orchestrate-plan-check`, `planning-stats`, `progress-report`, `pstack-docs-check`, and `verification-map-check` to each module's `run(rest)`. Only the first seven of those modules are shown here. `-h`/`--help` as the first argument prints top-level help; no argument prints it to stderr with `USAGE`.
- `rust/gsd/src/lib.rs` declares the public modules, plus private `pyread`, `pyregex`, and `roadmap`.
- `rust/gsd/src/args.rs` is called by every shown `run`: constants `FAILED=1`, `USAGE=2`; `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`; types `Spec{values,flags,python_only,operand}`, `Parsed::Help|Values`, `Unusable`; and `parse`, `is_value`, `split_attached`. Callers typically match `Help` to `args::help(HELP)`, `Values` to their logic, and `Err` to `args::usage_error(COMMAND, ...)`.
- Each shown subcommand exposes `pub fn run(arguments: &[&[u8]]) -> ExitCode` in `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs`, with its own `SPEC` and `HELP`.
- `rust/gsd/src/files.rs` supplies `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath` (mostly `pub(crate)`), and public `resolve`, `is_dir`, `is_file`, `walk`; `stat` is `pub(crate)`. `rust/gsd/src/codebase_inventory.rs` also exports `pub(crate) fn extension` used by `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory`.

## Contracts
- In `rust/gsd/src/args.rs`, `parse` always adds `-h`/`--help`; defers unknown arguments so a later help request still returns `Parsed::Help`; treats any argument starting `-h` (unless `-h=`) as help; allows at most one operand; after `--` takes at most one operand and makes any further argument unknown; returns `("expected one argument", name)`, `("takes no value", name)`, or `("unrecognized argument", argument)`. `python_only` names count as known options but are never stored in `Values`. `is_value` accepts non-dash text, a lone `-`, and dash text that names no known option and is a number (`\d+` or `\d*\.\d+`) or contains a space.
- `print`/`print_bytes` return `SUCCESS` only after write and flush succeed, else `FAILED`; `warn` discards its own write result. `printable` replaces every ASCII control byte with `?` before lossy UTF-8 conversion. Most callers take the last occurrence of a repeated value option (via `rev().find` or `last()`), and several discard empty values.
- `bench_claim_check::check` requires non-empty `--claims` and `--root`, errors `USAGE` for a missing/non-directory root, missing claims file, unreadable or non-UTF-8 or malformed claims, and empty claim lists, and `FAILED` for too-deep JSON or filesystem look failures. Its report counts a claim evidenced only when `backed` encodes the path without NUL, resolves evidence and root, and finds a file under the resolved root; unproven claims change a successfully printed report's exit to `FAILED`.
- `cli_agent_lint` orders all `--input` values before all `--help-file` values, reads stdin only when no targets were loaded and stdin is not a terminal, and distinguishes `Unusable` (`USAGE`) from `Failed` (`FAILED`). A successfully printed report exits `FAILED` exactly when any finding has severity `blocker`; the five `RULES` findings are recorded as `warning`.
- `codebase_inventory` requires a non-empty `--root` naming a directory; unreadable directories and files become findings rather than aborting, while a path rejected by `files::is_file` during the walk aborts with `FAILED`. A successfully printed report exits `FAILED` exactly when `findings` is non-empty.
- `cursor_sdk_scan` accepts `--input FILE`, `--input -`, `--root`, or non-terminal stdin; findings never change the exit code, which comes from `print_bytes`, `Unusable` (`USAGE`), or `Failed` (`FAILED`, including nested-too-deep JSON and unencodable report paths). Only sources whose path passes `has_source_suffix` for `.ts`/`.js`/`.mjs` and whose unmasked text imports `@​cursor/sdk` produce findings.
- `docs_ingest_inventory` collects every `--root` value as a root, errors `USAGE` when there are none, when a root does not exist, or when no documents are found; a successfully printed report exits `FAILED` when `broken > 0 || unreadable > 0`. Broken-link checks skip empty, `#`, `//`, and scheme-prefixed targets.
- `harness_drift` maps `--source-root`/`--source` to source and any other value option to mirror, defaults empty repo to `.` and empty roots to `<​repo>/plugins/pstack` and `<​repo>/plugins/harness/pstack/claude-code`, and on success returns only the `print` result; unreadable paths return `FAILED` with no report.
- In `rust/gsd/src/files.rs`, `pure` drops empty and `.` components, preserves `..`, yields `.` for empty input, and keeps exactly two leading slashes. `resolve` walks components itself, expanding symlink targets of any chain length, and returns `Err` when the final metadata check reports `ELOOP` (40). `stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `Ok(None)` and propagates all other errors with the path. `walk` skips directories it cannot open but errors if an entry read fails.

## Connections
- All shown code depends on `std` Unix byte extensions (`OsStrExt`, `OsStringExt`), so paths and arguments are handled as bytes and, in several modules, as `Vec<​u32>` code points via `crate::pytext`.
- `crate::args` depends on every shown subcommand's entry point; the subcommands depend on `crate::pyjson` (`loads`, `dumps`, `dumps_unicode`, `Value`, `Loaded`, `LoadError`), `crate::pytext`, and `crate::files`. `bench_claim_check`, `cursor_sdk_scan`, and `docs_ingest_inventory` also use `codebase_inventory::extension`; `codebase_inventory` additionally uses external `gsd_run::pyfmt::repr_bytes`.
- External crates shown: `regex` (`bench_claim_check`, `cli_agent_lint`, `cursor_sdk_scan`, `docs_ingest_inventory`) with lazily built patterns whose construction panics via `expect` on failure, and `sha2` (`codebase_inventory` via hashing in `docs_ingest_inventory` and `harness_drift`).

## Review notes
- Check exit-code precedence: several `run` functions return `FAILED` only when printing succeeded and a condition holds, so write failures mask finding-based failures.
- Check any `Spec` change against `parse`: adding a value option affects `is_value` decisions for following arguments, and `python_only` options consume a following value position in `parse` despite storing nothing.
- Check ordering assumptions: reports sort by `Vec<​u32>` code points, `BTreeMap`/`BTreeSet`, or explicit `sort`, not by raw bytes.
- Check symlink and root-containment changes in `files::resolve` and its callers (`backed`, `Inventory::of`, `harness_drift::build`), especially unresolved non-existent tails, `..` after links, and loop handling.
- Check stdin branches: `cli_agent_lint` and `cursor_sdk_scan` differ in when non-JSON stdin text is accepted and how non-UTF-8 stdin is reported.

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
