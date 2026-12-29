<!-- openwiki:v1 {"module":"rust","sourcesHash":"3aa30515700c0478e3d27fa70da37b51295f30e5644311b2354a23dd29e6b3d2","sourceSha":"369803edb04fe68b22febd0d3164bc3de6f24b38","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs","rust/gsd/src/args.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides Rust implementations of run-state decisions, run-record handling, Python-compatible formatting, secret redaction, and two directory-reporting commands.

## Interface

`rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, `redact`, and `store`; `rust/gsd/src/lib.rs` exports `args`, `codebase_inventory`, `files`, `harness_drift`, `pyjson`, and `pytext`.

`rust/gsd-run/src/kernel.rs` exports `State` with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, and `exit_code`; `Evidence` with `ALL`, `holds`, and `code`; `Facts` with `declared`, `passed`, `checks`, and `stands`; plus `decide` and `request_line`. `rust/gsd-run/src/store.rs` exports `STATE_ROOT`, `Error`, `Result`, and `Store` with `open`, `transition`, `resume`, and `facts`. `rust/gsd-run/src/main.rs` parses `transition`, `resume`, and `status` invocations and calls `Store::open`, `Store::transition`, or `Store::resume`.

`rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`. `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`. `rust/gsd/src/args.rs` exports `FAILED`, `USAGE`, `print`, `help`, `warn`, `printable`, `usage_error`, `Spec`, `Parsed`, `Unusable`, `parse`, `is_value`, and `split_attached`. `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk`. `rust/gsd/src/pyjson.rs` exports `Value` and `dumps`; `rust/gsd/src/pytext.rs` exports `decode`. `rust/gsd/src/main.rs` dispatches byte-level subcommand names to `codebase_inventory::run` or `harness_drift::run`.

## Contracts

In `rust/gsd-run/src/kernel.rs`, `Done`, `Blocked`, and `Failed` have no outgoing transitions. Other allowed moves are defined solely by `State::next`. `decide` also requires `Facts::stands` for `Done`: `declared` and `passed` true, at least one check, and every check named with `CommandPassed` or `ArtefactPresent`. `Evidence::Invalid`, `CommandFailed`, and `ArtefactMissing` never hold. `State::exit_code` returns `4` for `Done`, `3` for `Blocked` and `ParkedHitl`, and `0` otherwise.

In `rust/gsd-run/src/store.rs`, `Store::open` returns `Error::Usage` when the registry cannot be read, is invalid JSON, or lacks a `tools` array. `find` returns usage errors for zero or multiple matching run records and corrupt-record usage errors for non-object records, unknown status, missing or non-object transitions, missing `tool`/`run_id`, or identity mismatched with the record path. `state_path` returns `Error::Refused` when the resolved path is outside `<​repo>/.gsd/`. `checked_run_id` accepts only ASCII alphanumeric starts followed by ASCII alphanumerics, `.`, `_`, or `-`. `transition` holds the record lock across re-reading and mutation, persists before releasing a terminal claim, and returns the target state's exit code. `release_claim` ignores all failures. `atomic_write` writes a same-directory temporary file, syncs it, renames it over the target, and removes the temporary file after failure.

In `rust/gsd-run/src/redact.rs`, `scrub` repeatedly applies eight matchers in fixed order for at most ten passes; if changes still occur after ten passes it returns `[redacted:unstable]`. `scrub_value` scrubs strings and object keys recursively. In `rust/gsd-run/src/pyfmt.rs`, `dumps` escapes characters at or above U+007F as UTF-16 `\uXXXX` sequences; `repr_bytes` uses surrogate escapes `\udcXX` for invalid UTF-8 bytes.

## Connections

`rust/gsd-run/src/store.rs` depends on `kernel` for decisions, `pyfmt` for output and messages, and `redact` for notes and stored verdicts. `rust/gsd-run/src/main.rs` depends on `Store`, `pyfmt`, and `serde_json::Value`. `rust/gsd/src/codebase_inventory.rs` depends on `args`, `files`, `pyjson`, `pytext`, and `gsd_run::pyfmt`. `rust/gsd/src/harness_drift.rs` depends on `args`, `files`, `pyjson`, `pytext`, and `sha2`. Visible external dependencies also include `serde`, `serde_json`, and `libc` in `rust/gsd-run/src/store.rs`.

## Review notes

Check `State` declaration order and `State::next` order when changing `rust/gsd-run/src/kernel.rs`: order feeds `request_line` bytes and refusal-message ordering. Check every `Evidence` variant against `holds`, `code`, `Store::evidence`, and `verdict_errors`. When changing `rust/gsd-run/src/store.rs`, verify path resolution, run-id validation, duplicate-record handling, lock lifetime, atomic replacement, artefact containment, and claim release together. When changing `rust/gsd-run/src/redact.rs`, test matcher boundaries, repeated passes, and unstable replacement. When changing `rust/gsd-run/src/pyfmt.rs`, `rust/gsd/src/pyjson.rs`, or `rust/gsd/src/pytext.rs`, test non-ASCII, invalid UTF-8, surrogates, sorting, and escaping. When changing `rust/gsd/src/args.rs` or `rust/gsd/src/files.rs`, test attached values, unknown arguments, `--`, symlink chains, and symlink loops.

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
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
