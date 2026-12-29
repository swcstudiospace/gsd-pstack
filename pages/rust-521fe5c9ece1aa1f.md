<!-- openwiki:v1 {"module":"rust","sourcesHash":"346ec38106e9dbee33fc44bad95ca3061d181259ba77c84e8670a0e8a9183283","sourceSha":"6539e1fcebcda2144d1d47eeb66fc96b7be44024","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase implements two Rust crates that provide run-state transitions and several read-only inventory and checking commands.

## Interface

- `rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, `redact`, and `store`.
- `rust/gsd-run/src/kernel.rs` exports `State` with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, and `exit_code`; `Evidence` with `ALL`, `holds`, and `code`; `Facts` with `stands`; plus `decide` and `request_line`. `rust/gsd-run/src/store.rs` calls `decide`, `State`, `Evidence`, and `Facts`.
- `rust/gsd-run/src/store.rs` exports `STATE_ROOT`, `Error::{Refused, Usage}`, `Result`, and `Store::{open, transition, resume, facts}`. `rust/gsd-run/src/main.rs` calls `Store::open`, `transition`, and `resume`.
- `rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`. `rust/gsd-run/src/store.rs` and `rust/gsd-run/src/main.rs` call them; `rust/gsd/src/codebase_inventory.rs` also calls `pyfmt::repr_bytes`.
- `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`, called by `rust/gsd-run/src/store.rs`.
- `rust/gsd-run/src/main.rs` provides the `gsd-run` binary with `transition`, `resume`, and `status` commands. Non-`transition` commands call `Store::resume`.
- `rust/gsd/src/lib.rs` exports `args`, `bench_claim_check`, `codebase_inventory`, `docs_ingest_inventory`, `files`, `harness_drift`, `pyjson`, and `pytext`.
- `rust/gsd/src/main.rs` dispatches byte arguments to `bench_claim_check::run`, `codebase_inventory::run`, `docs_ingest_inventory::run`, and `harness_drift::run` in `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs`.
- `rust/gsd/src/args.rs` exports `FAILED`, `USAGE`, `print`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `is_value`, and `split_attached`, used by the four `gsd` subcommands.
- `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk`. `rust/gsd/src/pyjson.rs` exports `Value`, `dumps`, `Loaded`, `LoadError`, and `loads`. `rust/gsd/src/pytext.rs` exports `decode`.

## Contracts

- `State::next` in `rust/gsd-run/src/kernel.rs` defines allowed moves. `Done`, `Blocked`, and `Failed` have no outgoing moves. `decide` also requires `Facts::stands` for `Done`: `declared` and `passed` are true, `checks` is non-empty, and every check is named with holding evidence.
- `State::exit_code` returns `4` for `Done`, `3` for `Blocked` and `ParkedHitl`, and `0` otherwise. `rust/gsd-run/src/main.rs` maps parse failure and `Error::Usage` to `2`, and `Error::Refused` to `3`.
- `Store::find` in `rust/gsd-run/src/store.rs` requires exactly one matching record, an object with known `status`, object-only `transitions`, `tool`, and `run_id` matching its path. `checked_run_id` accepts only ASCII alphanumeric starts followed by alphanumerics, `.`, `_`, or `-`.
- `Store::state_path` rejects resolved paths outside `<​repo>/.gsd/`. `Store::transition` holds the record lock from re-read through persistence and claim release, appends a numbered transition, and releases the active claim only for terminal targets.
- `scrub` in `rust/gsd-run/src/redact.rs` applies eight matchers in fixed order, repeats up to ten passes, and returns `[redacted:unstable]` if changes continue. `scrub_value` scrubs object keys and string values.
- `loads` in `rust/gsd/src/pyjson.rs` rejects malformed input, nesting beyond depth `990`, and whole numbers over `4300` digits as `TooDeep` or `Malformed` as applicable.

## Connections

- `rust/gsd-run/src/store.rs` depends on `kernel`, `pyfmt`, and `redact`, plus `serde_json`, the filesystem under `.gsd`, a tools registry JSON file, and `libc` file locking.
- `rust/gsd-run/src/main.rs` reads the verdict file as JSON and resolves the default registry as `omp-plugin/registry/tools.json` under the checkout derived from the executable path.
- The `gsd` subcommands depend on `args`, `files`, `pyjson`, and `pytext`; `bench_claim_check` and `docs_ingest_inventory` also use `regex`, `docs_ingest_inventory` and `harness_drift` use `sha2`, and `codebase_inventory` supplies `extension` to other modules.

## Review notes

- Check changes to `State::next`, `State::ALL` order, `Evidence::code`, and `request_line` together: state order, refusal-message order, and kernel request bytes all derive from them.
- Check `Facts::stands`, `Store::facts`, `Store::evidence`, and `Store::verdict_errors` together when verdict shapes change; `decide` and refusal messages use different paths.
- Check lock acquisition, re-read, persistence, and claim release ordering in `Store::transition`, and preserve artefact paths in `scrub_verdict`.
- Check `pyjson` and `pytext` code-point ordering and surrogate handling together, since sorting and JSON output depend on both.
- Check `args::parse` and `args::is_value` against each subcommand's `Spec`, including `python_only` options and attached values.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
