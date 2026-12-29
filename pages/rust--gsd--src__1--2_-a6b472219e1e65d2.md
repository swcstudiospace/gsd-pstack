<!-- openwiki:v1 {"module":"rust/gsd/src (1/2)","sourcesHash":"024446abb1e7b0f66f4e29d21383fa89fc3a7a824f611ae89b0be9cdda282ad7","sourceSha":"6689eeeb9be138f393139b733c3c9737fb5aef9b","sources":["rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/pstack_docs_check.rs"]} -->
# rust/gsd/src (1/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements the Rust ports of the `gsd` subcommands in `rust/gsd/src/lib.rs`, sharing byte-level argument parsing, `pathlib`-style path handling, and JSON reporting.

## Interface

- `rust/gsd/src/main.rs`: `main() -> ExitCode` dispatches the first argument to `bench-claim-check`, `cli-agent-lint`, `codebase-inventory`, `docs-ingest-inventory`, `harness-drift`, `new-plugin-pr-check`, or `pstack-docs-check`; `-h`/`--help` prints top-level help, an unknown name calls `args::usage_error`, and no argument prints help to stderr with `USAGE`.
- Each subcommand module exposes `run(arguments: &[&[u8]]) -> ExitCode`: `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, `rust/gsd/src/harness_drift.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/pstack_docs_check.rs`.
- `rust/gsd/src/args.rs`: constants `FAILED = 1` and `USAGE = 2`; functions `print`, `help`, `warn`, `printable`, `usage_error`, `parse`, `is_value`, `split_attached`; types `Spec`, `Parsed`, `Unusable`. Every `run` calls `args::parse` with its own `SPEC`, then `args::help` or `args::usage_error` on those branches.
- `rust/gsd/src/files.rs`: `resolve`, `is_dir`, `is_file`, `walk` are `pub`; `pure`, `join`, `parent`, `normpath`, `stat` are crate-internal. `rust/gsd/src/codebase_inventory.rs` also exports crate-internal `extension`, reused by `bench_claim_check.rs` and `docs_ingest_inventory.rs`.

## Contracts

- `args::parse` builds its known-option list from `-h`, `--help`, `spec.values`, `spec.flags`, and `spec.python_only`. It returns `Parsed::Help` for `--help` and for arguments starting with `-h` unless the third byte is `=`; it defers the first unknown argument so a later help request still wins, then returns `Err(("unrecognized argument", _))`. A value option without an attachable or following value returns `("expected one argument", name)`; a flag with `=value` returns `("takes no value", name)`. At most one operand is stored under `spec.operand`; extra operands or tokens after `--` become the unknown argument.
- `args::print` returns `SUCCESS` only if both `writeln!` and `flush` succeed, otherwise `FAILED`. `args::warn` discards its write result. `args::printable` replaces each ASCII control byte with `?` and decodes with `String::from_utf8_lossy`. `args::usage_error` writes `"{command}: error: {message}: {printable}"` to stderr and returns `USAGE`.
- Subcommands that emit a report return `FAILED` when the report indicates failure only if printing succeeded; a failed print's code is returned instead. Patterns are: `bench_claim_check.rs` evidenced/total, `cli_agent_lint.rs` any blocker finding, `codebase_inventory.rs` non-empty findings, `docs_ingest_inventory.rs` broken links or unreadable files, `new_plugin_pr_check.rs` non-empty reasons, `pstack_docs_check.rs` non-empty findings.
- Usage versus failure split is per-module via local `Stop::Unusable`/`Stop::Failed` (or equivalent): missing required options, missing/non-directory roots, and malformed input map to `USAGE`; `LoadError::TooDeep` and unreadable-path errors from `files::stat` map to `FAILED`. `harness_drift.rs` has no local `Stop`: `build`/`inventory`/`digest` errors become one `cannot read {path}` warning and `FAILED`.
- `files::resolve` returns `Err(resolved)` only when the final metadata error is `ELOOP` (40); `stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `Ok(None)` and all other errors to `Err((path, error))`, which `is_dir`/`is_file` propagate as `Err(path)`.

## Connections

- All subcommands depend on `crate::args` and `crate::pyjson` (`dumps`, plus `loads`/`LoadError`/`Loaded` where JSON is read); text handling uses `crate::pytext` and `crate::files`. `codebase_inventory.rs` depends on `gsd_run::pyfmt::repr_bytes`.
- `bench_claim_check.rs`, `cli_agent_lint.rs`, `docs_ingest_inventory.rs`, and `pstack_docs_check.rs` use the `regex` crate with `LazyLock` patterns; `docs_ingest_inventory.rs` and `harness_drift.rs` use `sha2::Sha256`.
- Filesystem access is through `std::fs` plus `files::stat`/`resolve`/`walk`; Unix byte paths are used throughout via `OsStrExt`.

## Review notes

- Check any `SPEC` change against `parse`: `python_only` names consume a following separated token's position as known options in `is_value`, but are recorded as unknown unless also in `flags`; repeatable-option callers rely on `given` order or on reverse search for last-wins.
- Check exit-code changes where `args::print` failure must not be overwritten by the findings-based `FAILED`, and where empty option values are filtered differently: `bench_claim_check.rs` and `pstack_docs_check.rs` drop empty values, `new_plugin_pr_check.rs` treats an empty `--fixture-file` as `Failed`, and `harness_drift.rs` treats empty roots as unset.
- Check containment logic after `files::resolve` in `bench_claim_check.rs` (`path.starts_with(root)`) and `codebase_inventory.rs` symlink handling, including loop, escaping, ancestor, and broken-link branches.
- Check ordering: several modules sort or key by `Vec<​u32>` code points decoded through `pytext::decode`, and `cli_agent_lint.rs` orders `--input` paths before `--help-file` paths by iterating `SPEC.values`, not argument order.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/pstack_docs_check.rs`
