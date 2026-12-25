<!-- openwiki:v1 {"module":"rust","sourcesHash":"f38d4d62257d390aa0682d30fe02c88603f5189b9528cb82da563b1af6817a96","sourceSha":"24b5b2b7ba13e9a4e0ef1f6590d5829eddec8cd6","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/store.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This Rust crate implements run-state decisions, persisted run records, and a command-line interface for moving runs between states.

## Interface

`rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, and `store`.

`rust/gsd-run/src/kernel.rs` exports `State` (`Selected`, `Running`, `Verifying`, `ParkedHitl`, `Done`, `Blocked`, `Failed`) with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, `exit_code`; `Evidence` (`CommandPassed`, `CommandFailed`, `ArtefactPresent`, `ArtefactMissing`, `Invalid`) with `ALL`, `holds`, `code`; `Facts { declared, passed, checks }` with `stands`; `decide(source, target, facts) -> bool`; and `request_line(source, target, facts) -> Vec<​u8>`. No caller of `request_line` appears in the given sources.

`rust/gsd-run/src/store.rs` exports `STATE_ROOT` (`.gsd`), `Error::Refused`/`Error::Usage`, `Result<​T>`, and `Store` with `open(repo, registry)`, `transition(run_id, to, verdict, note) -> Result<​(u8, Value)>`, `resume(run_id) -> Result<​Value>`, and `facts(tool_name, verdict) -> Facts`.

`rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, and `str_of` for `serde_json::Value`.

`rust/gsd-run/src/main.rs` is the binary: it parses `[--repo DIR] [--registry FILE] {transition,resume,status} --run ID [--to STATE] [--verdict FILE] [--note TEXT] [--json]`, calls `Store::open`, then `Store::transition` for `transition` and `Store::resume` otherwise (so `status` and `resume` take the same path, with exit code `0`), printing payload values via `pyfmt::dumps` (with `--json`) or `pyfmt::str_of` per object key.

## Contracts

`State::next` allows: `Selected -> [Running, Blocked, Failed, ParkedHitl]`; `Running -> [Verifying, Blocked, Failed, ParkedHitl]`; `Verifying -> [Done, Running, Blocked, Failed]`; `ParkedHitl -> [Running, Blocked, Failed]`; terminal states (`Done`, `Blocked`, `Failed`) allow nothing. `exit_code` is `4` for `Done`, `3` for `Blocked`/`ParkedHitl`, else `0`.

`Facts::stands` requires `declared && passed`, a non-empty `checks` list, and every check named with holding evidence (`CommandPassed` or `ArtefactPresent`). `decide` requires `source.allows(target)`, and additionally `facts.stands()` when the target is `Done`.

In `rust/gsd-run/src/store.rs`, `transition` rejects an unknown target name and corrupt records (missing or unknown `status`, missing `tool`, missing `transitions`) as `Error::Usage`; a disallowed move returns `Error::Refused` listing the allowed targets or `terminal`; a `Done` move not standing returns `Error::Refused` with messages from `verdict_errors`. On success it inserts `status` (and `verdict` for `Done`), appends a `transitions` entry with `seq`, `from`, `to`, `at`, `note` (defaulting to `"<​from> -> <​to>"`), persists, releases the active claim for terminal targets, and returns `target.exit_code()`.

Evidence classification in `evidence`: a non-object is `Invalid`; an object with a `command` key and no `artefact` is `CommandPassed` only if `exit_code` is the number `0`, otherwise `CommandFailed`; an object without `command` and with `artefact` is `ArtefactPresent` only if `artefact_exists`, otherwise `ArtefactMissing`; any other combination is `Invalid`. `facts` sets `declared` only if the verdict's `leg` is among the tool's `verification.playbooks`, `verification.artefacts`, and truthy `verification.ww_task`; `passed` only if `result == "pass"`; each check pairs truthiness of `name` with its evidence.

`Store::open` fails with `Error::Usage` when the registry is unreadable, invalid JSON, or lacks a `tools` array. `find` fails with `Error::Usage` when zero or multiple `<​tool>/runs/<​run_id>.json` records match, or the record is not a JSON object. `state_path` returns `Error::Refused` when a resolved path is outside `<​repo>/.gsd/`. `artefact_exists` requires the path to exist and resolve to somewhere inside the repo other than the repo itself.

`main` maps argument-parse failure to usage text and exit `2`, `Error::Refused` to `REFUSED: ...` and exit `3`, and `Error::Usage` to `ERROR: ...` and exit `2`; `say` ignores stdout write errors.

## Connections

`store` depends on `kernel` (`decide`, `State`, `Evidence`, `Facts`) and `pyfmt` (`dumps`, `repr`, `repr_str`); `main` depends on `store` and `pyfmt`; `kernel` and `pyfmt` depend only on `serde_json`/`serde` (and `std`). Records live under `<​repo>/.gsd/<​tool>/runs/<​run_id>.json` with an `active.json` claim per tool. When `--registry` is absent, `main` derives it from the executable path: the checkout two levels above a `rust/target` ancestor, joined with `omp-plugin/registry/tools.json`, and only if that file exists. `kernel::request_line` encodes source, target, `declared`/`passed` flags, and per-check name flags plus evidence codes (`c`/`f`/`a`/`m`/`i`) as bytes.

Persisting uses a temporary file in the target directory (created with mode `0o600`), `sync_all`, then rename over the target. Claim release locks `active.json` and, only when its `run_id` matches, overwrites it in place with a `terminal` claim. Timestamps are computed from `SystemTime` by a civil-from-days conversion in `store.rs`.

## Review notes

Check any change to `State::next` ordering, since that order appears in refusal messages. Check `decide` and `Facts::stands` together: bypassing either admits `Done` without a standing verdict. Check `evidence` and `verdict_errors` stay consistent, as both classify the same evidence objects. Check `exit_code_is_zero` and `truthy` for Python-value edge cases (for example `false` or `0.0` as an exit code). Check `resolve` and `state_path`/`artefact_exists` on symlinked and non-existent paths. Check `pyfmt::dumps` non-ASCII escaping and `repr_str` quote selection, since output is compared as text. Check `parse` in `main.rs` for flag placement rules: global flags only before the subcommand, `--to`/`--verdict`/`--note` only for `transition`, and `--json` without an inline value.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/store.rs`
