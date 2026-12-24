<!-- openwiki:v1 {"module":"rust","sourcesHash":"67063d1daa7d98a7f7500791b103395ddecad10609d18683b23b98f4a75edcec","sourceSha":"12c3d1564d972cd265fefa403c2dcef7aa02866e","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/store.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

The `rust` module implements run-state decisions, on-disk run records, Python-shaped JSON and text formatting, and the `gsd-run` command-line front end.

## Interface

`rust/gsd-run/src/lib.rs` declares public modules `kernel`, `pyfmt`, and `store`. `rust/gsd-run/src/main.rs` is the binary and calls `Store::open`, `Store::transition`, `Store::resume`, `pyfmt::dumps`, and `pyfmt::str_of`.

`rust/gsd-run/src/kernel.rs` exports `State` (`ALL`, `name`, `parse`, `next`, `terminal`, `allows`, `exit_code`), `Evidence` (`ALL`, `holds`, `code`), `Facts` (`stands`), `decide`, and `request_line`. `rust/gsd-run/src/store.rs` calls `decide`, `State::parse`, and `State` and `Evidence` accessors; `request_line` has no caller in the shown sources.

`rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, and `str_of`. `rust/gsd-run/src/store.rs` uses `dumps`, `repr`, and `repr_str`.

`rust/gsd-run/src/store.rs` exports `STATE_ROOT`, `Error::{Refused, Usage}`, `Result`, and `Store::{open, transition, resume, facts}`.

## Contracts

`State::next` fixes the allowed targets: `Selected` to `Running`, `Blocked`, `Failed`, `ParkedHitl`; `Running` to `Verifying`, `Blocked`, `Failed`, `ParkedHitl`; `Verifying` to `Done`, `Running`, `Blocked`, `Failed`; `ParkedHitl` to `Running`, `Blocked`, `Failed`. `Done`, `Blocked`, and `Failed` are terminal and allow no targets. `exit_code` returns `4` for `Done`, `3` for `Blocked` and `ParkedHitl`, and `0` otherwise.

`decide` requires `source.allows(target)`, and for `Done` also `Facts::stands`: `declared` and `passed` true, `checks` non-empty, and every check named with evidence that `holds` (`CommandPassed` or `ArtefactPresent`). In `Store::transition`, facts are built only when the target is `Done` and a verdict is present; otherwise `Facts::default` is used.

`Store::open` returns `Error::Usage` when the registry is unreadable, is invalid JSON, or has no `tools` array. `Store::find` searches `<​repo>/.gsd/*/runs/<​run_id>.json`, sorts candidates, and returns `Usage` for zero matches, multiple matches, invalid JSON, or a non-object record. Records with missing or unknown `status`, missing `tool`, `run_id`, or `transitions` are reported as corrupt via `Usage`.

In `transition`, an unknown target state is `Usage`; a disallowed move is `Refused` with the allowed list or `terminal`; a `Done` move whose verdict does not stand is `Refused` with messages from `verdict_errors`, or corrupt via `Usage` when the record's tool is not in the registry. On success it sets `status`, stores the verdict only for `Done`, appends a transition entry with `seq`, `from`, `to`, `at`, and `note`, persists the record, and releases the active claim when the target is terminal. `resume` returns status, terminal and interrupted flags, the last transition, transition count, whether a non-null verdict is recorded, an `owed` string per state, `next_allowed`, and the record path; it returns `Usage` for unknown status or missing `transitions`.

`state_path` resolves paths and returns `Refused` when the result is outside resolved `<​repo>/.gsd/`. `artefact_exists` requires a string path that exists, resolves inside the repo, and is not the repo itself. `evidence` returns `Invalid` for non-objects and for objects that do not match exactly one of the command or artefact shapes; command evidence passes only when `exit_code` is the integer `0`.

## Connections

`rust/gsd-run/src/store.rs` depends on `crate::kernel` and `crate::pyfmt`, `serde_json`, and Unix-only `FileExt` and `OpenOptionsExt` for file locking and mode `0o600`. It reads the registry file, verdict files, and records under `.gsd`, and writes records through a temporary file beside the target followed by rename. `rust/gsd-run/src/main.rs` defaults the repo to `.` and the registry to `../../omp-plugin/registry/tools.json` relative to `CARGO_MANIFEST_DIR`. `rust/gsd-run/src/kernel.rs` has no shown dependencies beyond the standard library types it uses.

## Review notes

Check `State` variant order before changing it: `request_line` encodes states as `b'0' + state as u8`, and `next` order appears in refusal messages. Check any change to `exit_code`, `Error` mapping in `main.rs` (exit `2` for usage, `3` for refusals), and the `status` command in `main.rs`, which falls through to `Store::resume` with code `0`. In `pyfmt.rs`, check non-ASCII escaping in `dumps`, quote selection and control-character escaping in `repr_str`, and number rendering. In `store.rs`, check path resolution in `resolve` and `state_path`, the sorted ambiguity handling in `find`, temporary-file cleanup in `atomic_write`, and that `release_claim` ignores errors from its inner operation.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/store.rs`
