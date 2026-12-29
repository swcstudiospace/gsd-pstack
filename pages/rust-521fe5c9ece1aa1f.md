<!-- openwiki:v1 {"module":"rust","sourcesHash":"af3517572d497855406b3276b203783049380016fc3f2dba7c2c39594c5120c8","sourceSha":"6f37759bb1b0e6b1e5da6c25c45d6df5050ed937","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs","rust/gsd/src/args.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides Rust ports of the Python run engine and `/gsd-poteto` subcommands, intended to match their records, output and exit codes.

## Interface (exported names and what calls them)

The `gsd-run` library in `rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, `redact` and `store`; the `gsd` library in `rust/gsd/src/lib.rs` exports `args`, `codebase_inventory`, `docs_ingest_inventory`, `files`, `harness_drift`, `pyjson` and `pytext`.

`rust/gsd-run/src/main.rs` exposes the binary `gsd-run` with subcommands `transition`, `resume` and `status`; `run` calls `Store::open`, `Store::transition` for `transition`, and `Store::resume` otherwise, formatting payloads via `pyfmt::dumps` or `pyfmt::str_of`. `rust/gsd/src/main.rs` dispatches byte-level subcommand names to `codebase_inventory::run`, `docs_ingest_inventory::run` and `harness_drift::run`.

In `rust/gsd-run/src/kernel.rs`, `State`, `Evidence`, `Facts`, `decide` and `request_line` form the decision API; `Store::transition` in `rust/gsd-run/src/store.rs` is the shown caller of `decide`. `Store::open`, `Store::transition`, `Store::resume`, `Store::facts`, `Error` and `STATE_ROOT` are the store surface. `rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes` and `str_of`; `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`.

Shared helpers in `rust/gsd/src/args.rs` are `Spec`, `Parsed`, `parse`, `is_value`, `split_attached`, `print`, `help`, `warn`, `printable` and `usage_error`; `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file` and `walk`; `rust/gsd/src/pyjson.rs` exports `Value` and `dumps`; `rust/gsd/src/pytext.rs` exports `decode`.

## Contracts (invariants and failure behaviour the code enforces)

`State::next` in `rust/gsd-run/src/kernel.rs` defines allowed moves; `Done`, `Blocked` and `Failed` have none and are `terminal`. `Facts::stands` requires `declared && passed`, a non-empty `checks` list, and every check named with `Evidence::holds`. `decide` allows a move only if `source.allows(target)` and, for `Done`, `facts.stands()`.

`Store` in `rust/gsd-run/src/store.rs` separates `Error::Refused` from `Error::Usage`; `main.rs` maps them to exits 3 and 2, successful transitions to `State::exit_code` (`Done` 4, `Blocked`/`ParkedHitl` 3, else 0). `state_path` refuses resolved paths outside `<​repo>/.gsd/`; `checked_run_id` accepts only ASCII alphanumerics plus `.`, `_`, `-` after an alphanumeric first character; `find` rejects missing, ambiguous or corrupt records, including mismatched `status`, `transitions`, `tool`, `run_id` or path identity. `transition` holds `lock_record` across re-read, persist and claim release, persists via `atomic_write`, and stores `Done` verdicts through `scrub_verdict`, which preserves artefact paths.

`scrub` in `rust/gsd-run/src/redact.rs` applies its eight matchers repeatedly up to 10 passes and returns `[redacted:unstable]` if still changing. `args::parse` in `rust/gsd/src/args.rs` implements no-operand, `allow_abbrev=False`-style parsing and defers unknown arguments so later `--help` can win. `files::resolve` in `rust/gsd/src/files.rs` returns an error for symlink loops; `stat` treats `NotFound`, `NotADirectory` and loop errors as absence and other failures as errors. `codebase_inventory.rs` and `docs_ingest_inventory.rs` in `rust/gsd/src/` return 1 for findings and 2 for usage errors as specified in their `HELP` strings; `harness_drift.rs` reports differences without treating drift itself as failure.

## Connections (what it depends on)

`rust/gsd-run/src/store.rs` depends on `serde_json`, the local `kernel`, `pyfmt` and `redact` modules, run records under `.gsd/<​tool>/runs/<​run_id>.json`, `<​tool>/active.json`, lock sidecars, and a tool registry JSON with a `tools` array. `rust/gsd-run/src/main.rs` derives the default registry as `omp-plugin/registry/tools.json` from the checkout containing `rust/target`. `rust/gsd/src/docs_ingest_inventory.rs` uses `regex` and `sha2`; `harness_drift.rs` uses `sha2`; `store.rs` uses `libc` for `O_NOFOLLOW`. The shown code references `runner.py`, `rattle/kernel`, `specs/Lib.antt`, `core_contract` and the Python inventory scripts as counterparts.

## Review notes (what to check when it changes)

Check transition tables, refusal wording, exit codes and Python-visible ordering in `kernel.rs`, `store.rs` and `args.rs`; check byte compatibility of `pyfmt::dumps`/`repr` and `pyjson::dumps`, including ASCII escaping and surrogate handling. Check path containment, artefact resolution inside the repo, symlink-loop handling and `resolve`/`pure`/`join` edge cases. Check that redaction patterns, boundaries and iterative passes in `redact.rs` still cover each matcher without altering non-secret text.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
