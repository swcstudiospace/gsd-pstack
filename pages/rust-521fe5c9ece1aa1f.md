<!-- openwiki:v1 {"module":"rust","sourcesHash":"c873fa713cd81fb36a03dd53bc1a3a2a41d96ede0b9a7c82a94576ff3f45f7e3","sourceSha":"01dd8fa0d3f550f4366417349c0a3f0e13ad96b1","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs","rust/gsd/src/args.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module provides two Rust binaries that implement run-state transitions over JSON run records and a read-only inventory comparison of plugin files.

## Interface

- `rust/gsd-run/src/kernel.rs` exports `State` with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, and `exit_code`; `Evidence` with `ALL`, `holds`, and `code`; `Facts` with `stands`; plus `decide` and `request_line`. `rust/gsd-run/src/store.rs` calls `decide` from `Store::transition`.
- `rust/gsd-run/src/store.rs` exports `Store`, `Error::{Refused, Usage}`, `Result`, and `STATE_ROOT`. `Store::open`, `transition`, `resume`, and `facts` are used by `rust/gsd-run/src/main.rs`, which dispatches the `transition`, `resume`, and `status` subcommands; both non-`transition` commands call `resume`.
- `rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`, used by `rust/gsd-run/src/store.rs` and `rust/gsd-run/src/main.rs`. `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`, used by `rust/gsd-run/src/store.rs` for notes and stored verdicts.
- `rust/gsd/src/lib.rs` exposes `rust/gsd/src/args.rs`, `rust/gsd/src/files.rs`, `rust/gsd/src/harness_drift.rs`, `rust/gsd/src/pyjson.rs`, and `rust/gsd/src/pytext.rs`. `rust/gsd/src/main.rs` dispatches only `harness-drift` to `harness_drift::run`; `rust/gsd/src/harness_drift.rs` calls `args`, `files`, `pyjson`, and `pytext`.

## Contracts

- `State::next` in `rust/gsd-run/src/kernel.rs` permits moves out of `Selected`, `Running`, `Verifying`, and `ParkedHitl`; `Done`, `Blocked`, and `Failed` return an empty slice and `terminal()` returns true. `decide` requires `allows` and, for target `Done`, `Facts::stands`.
- `Facts::stands` requires `declared`, `passed`, a non-empty `checks` vector, and every check named with evidence whose `holds()` is true (`CommandPassed` or `ArtefactPresent`). `exit_code` returns 4 for `Done`, 3 for `Blocked` and `ParkedHitl`, otherwise 0.
- `Store::transition` in `rust/gsd-run/src/store.rs` re-reads the record under an exclusive lock, returns `Error::Refused` for a disallowed move or a failing `Done` verdict, and `Error::Usage` for unknown states, corrupt records, invalid run ids, and I/O errors mapped through `From<​io::Error>`. `find` rejects records whose status, `transitions`, `tool`, `run_id`, or path-derived tool disagree, and rejects ambiguous run ids.
- `checked_run_id` accepts only `[A-Za-z0-9]` followed by alphanumerics, `.`, `_`, or `-`. `state_path` returns `Error::Refused` when the resolved path is outside `<​repo>/.gsd`. `artefact_exists` requires the path to exist, resolve inside the repository, and not equal the repository root.
- `scrub` in `rust/gsd-run/src/redact.rs` applies eight matchers in fixed order, repeating whole passes up to 10 times; if the text still changes it returns `[redacted:unstable]`. `scrub_value` rewrites object keys as well as string values, while `scrub_verdict` in `rust/gsd-run/src/store.rs` restores each check's `evidence.artefact` value afterwards.

## Connections

- `rust/gsd-run/src/store.rs` depends on `kernel`, `pyfmt`, and `redact`, plus `serde_json` and `libc` for record locking. `rust/gsd-run/src/main.rs` reads the tool registry (`omp-plugin/registry/tools.json` under the binary's checkout by default) and passes verdict files parsed as `serde_json::Value`.
- `rust/gsd/src/harness_drift.rs` depends on `sha2` for file digests, `rust/gsd/src/files.rs` for `resolve`, `is_dir`, `is_file`, and `walk`, `rust/gsd/src/pytext.rs` for decoding file names into code points, and `rust/gsd/src/pyjson.rs` for output.
- Both binaries depend on the filesystem layout: `.gsd/<​tool>/runs/<​run_id>.json`, `<​run_id>.lock` sidecars, and `active.json` claims in `rust/gsd-run/src/store.rs`; `plugins/pstack` and `plugins/harness/pstack/claude-code` defaults in `rust/gsd/src/harness_drift.rs`.

## Review notes

- Check any change to `State::next` ordering, `exit_code`, or the refusal-message construction in `rust/gsd-run/src/store.rs`, since the allowed-list string is built from `next()`.
- Check `Evidence` classification in `Store::evidence` and `exit_code_is_zero`: a command counts as passed only with integer `exit_code` 0, and evidence naming both or neither of command and artefact is `Invalid`.
- Check boundary handling in `rust/gsd-run/src/redact.rs` (preceding-character classes, minimum lengths, the `AKIA`/`ASIA` 20-byte total, JWT segment handling, bearer-token character counting) and in `rust/gsd/src/files.rs` `stat`, which returns `Err(path)` for failures other than not-found, not-a-directory, or link-loop.
- Check Unicode and byte handling in `rust/gsd-run/src/pyfmt.rs`, `rust/gsd/src/pyjson.rs`, `rust/gsd/src/pytext.rs`, and `rust/gsd/src/args.rs` `printable` and `is_value`, where surrogate, non-printable, and attached-value cases are handled explicitly.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
