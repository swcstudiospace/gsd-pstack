<!-- openwiki:v1 {"module":"rust/gsd-run","sourcesHash":"5504adfd86db745eb0d7776524a61026b9924be3e60969d4f536c650492ab0dd","sourceSha":"54a0cb2c5415737f6ffff64858dce8bd99691795","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs"]} -->
# rust/gsd-run

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements the `gsd-run` run-state engine: lifecycle decisions, persisted run records, and the `transition`/`resume`/`status` command-line behaviour.

## Interface

`rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, `redact`, and `store`; `rust/gsd-run/src/main.rs` is the binary crate using `Store`, `Error`, `pyfmt::dumps`, and `pyfmt::str_of`.

`rust/gsd-run/src/kernel.rs` exports `State` (`Selected`, `Running`, `Verifying`, `ParkedHitl`, `Done`, `Blocked`, `Failed`) with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, `exit_code`; `Evidence` (`CommandPassed`, `CommandFailed`, `ArtefactPresent`, `ArtefactMissing`, `Invalid`) with `ALL`, `holds`, `code`; `Facts { declared, passed, checks }` with `stands`; and free functions `decide` and `request_line`. No caller of `request_line` appears in the given sources.

`rust/gsd-run/src/store.rs` exports `STATE_ROOT`, `Error::{Refused, Usage}`, `Result<​T>`, and `Store::{open, transition, resume, facts}`. `rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, `str_of`. `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`.

`main.rs` parses `[--repo DIR] [--registry FILE] {transition,resume,status} --run ID [--to STATE] [--verdict FILE] [--note TEXT] [--json]`, supporting `--flag value` and `--flag=value`; `status` and `resume` both call `Store::resume`.

## Contracts

`State::next` is the sole transition table: `Selected→{Running,Blocked,Failed,ParkedHitl}`, `Running→{Verifying,Blocked,Failed,ParkedHitl}`, `Verifying→{Done,Running,Blocked,Failed}`, `ParkedHitl→{Running,Blocked,Failed}`, terminal states→`{}`. `decide` requires `source.allows(target)`, and for `Done` also `Facts::stands`: `declared && passed && !checks.is_empty() &&` every check named with `holds()` evidence. `exit_code`: `Done=4`, `Blocked|ParkedHitl=3`, else `0`.

`Store::open` returns `Usage` unless the registry reads, parses as JSON, and has a `tools` array. `checked_run_id` accepts only `[A-Za-z0-9][A-Za-z0-9._-]*`, else `Usage`. `Store::find` searches `<​repo>/.gsd/*/runs/<​run_id>.json`, requires exactly one match, an object record, a parseable `status`, all-object `transitions`, and `tool`/`run_id` matching the path; violations return `Usage` (none/ambiguous/corrupt). `state_path` returns `Refused` when the resolved path is outside resolved `<​repo>/.gsd/`.

`transition` holds the record lock from re-read through persist/claim-release, returns `Usage` for an unparsable target state, `Refused` listing allowed targets when the table forbids the move, and `Refused("completion refused: …")` from `verdict_errors` when `Done` lacks a standing verdict. On success it inserts the scrubbed verdict for `Done`, updates `status`, appends `{seq,from,to,at,note}` with `seq = len+1`, persists, releases the claim for terminal targets, and returns `(target.exit_code(), payload)`. `resume` derives `interrupted = !terminal`, `verdict_recorded`, `last_transition`, `next_allowed`, and a per-state `owed` string.

`Store::evidence` classifies an evidence object: `command` without `artefact` → passed iff `exit_code` is the integer `0`; `artefact` without `command` → present iff `artefact_exists` (string path joined to the repo which exists and resolves inside the repo, not equal to it); any other shape → `Invalid`. `redact::scrub` sweeps eight matchers in fixed order, repeating whole passes up to 10 times; if still changing it returns the entire string `"[redacted:unstable]"`, otherwise replacements are `[REDACTED]`.

## Connections

All state files live under `<​repo>/.gsd/<​tool>/runs/` plus `active.json` and `<​run_id>.lock` sidecars in `rust/gsd-run/src/store.rs`, written by temp-file-plus-rename with `sync_all`. It depends on `serde_json`, `serde`, `libc` (`O_NOFOLLOW`, flock via `FileExt`), and Unix-only `OsStrExt`/`OpenOptionsExt` in `rust/gsd-run/src/store.rs` and `rust/gsd-run/src/main.rs`. `default_registry` in `main.rs` derives the registry solely from the executable's own `rust/target` ancestor as `omp-plugin/registry/tools.json`, falling back to `Usage` if absent. `kernel::request_line` encodes source/target as `b'0' + discriminant`, booleans as `1`/`0`, and evidence as `c`/`f`/`a`/`m`/`i`.

## Review notes

Check any change to `State::next` ordering, `exit_code`, or `Evidence::code` against refusal-message text and `request_line` byte layout. Verify `Done` still requires a standing verdict from `Verifying` only, and that new evidence shapes map to `Invalid` rather than passing. In `store.rs`, confirm the lock is still held across re-read/persist/release, `state_path` containment is checked on resolved paths, artefact paths survive `scrub_verdict` unredacted while other verdict strings are scrubbed, and `pyfmt` output (`\uXXXX` escapes at/above U+007F, Python `repr` quoting/surrogate escapes) stays byte-identical.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
