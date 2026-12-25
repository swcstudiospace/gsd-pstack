<!-- openwiki:v1 {"module":"rust","sourcesHash":"114e98214435669e063dd93340014c7ea4f0bf12d87b86104d1c455ea616d090","sourceSha":"f5bef2d7b992bdf1da29ab1c705139d5197a2588","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This module implements the `gsd-run` library and binary for finding, transitioning, resuming, and reporting run records stored under a repository's `.gsd/` directory.

## Interface

`rust/gsd-run/src/lib.rs` exports four modules: `kernel`, `pyfmt`, `redact`, and `store`.

- `rust/gsd-run/src/kernel.rs` exports `State` with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, and `exit_code`; `Evidence` with `ALL`, `holds`, and `code`; `Facts` with `stands`; plus `decide` and `request_line`. `rust/gsd-run/src/store.rs` calls `decide`, `allows`, `next`, `terminal`, and `exit_code`; `request_line` and `Evidence::code` have no caller in the provided sources outside tests.
- `rust/gsd-run/src/store.rs` exports `STATE_ROOT`, `Error::{Refused, Usage}`, `Result`, and `Store` with `open`, `transition`, `resume`, and `facts`. `rust/gsd-run/src/main.rs` calls `open`, `transition`, and `resume`.
- `rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`. `rust/gsd-run/src/store.rs` calls `dumps`, `repr`, and `repr_str`; `rust/gsd-run/src/main.rs` calls `dumps` and `str_of`. `repr_str` calls `repr_bytes`.
- `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`. `rust/gsd-run/src/store.rs` calls `scrub` for transition notes and `scrub_value` via its local `scrub_verdict`.
- `rust/gsd-run/src/main.rs` provides the binary entry point with the `transition`, `resume`, and `status` subcommands; `resume` and `status` both invoke `Store::resume`. Its `parse`, `checkout_of`, `default_registry`, `say`, and `run` are private.

## Contracts

`State::next` fixes the transition table: `Selected` permits `Running, Blocked, Failed, ParkedHitl`; `Running` permits `Verifying, Blocked, Failed, ParkedHitl`; `Verifying` permits `Done, Running, Blocked, Failed`; `ParkedHitl` permits `Running, Blocked, Failed`; `Done`, `Blocked`, and `Failed` permit none and are terminal. `State::exit_code` returns 4 for `Done`, 3 for `Blocked` and `ParkedHitl`, and 0 otherwise. `Facts::stands` requires `declared` and `passed` true, at least one check, and every check named with evidence whose `holds` is true (`CommandPassed` or `ArtefactPresent` only). `decide` requires `allows` and, for target `Done`, `facts.stands()`.

`Store::open` returns `Error::Usage` when the registry is unreadable, invalid JSON, or lacks a `tools` array. `Store::find` searches `.gsd/<​tool>/runs/<​run_id>.json` sorted; zero matches yields a Usage error, more than one yields an ambiguity Usage error, and unreadable, invalid, or non-object records yield Usage errors. Records missing a known `status`, `tool`, or `transitions` are reported corrupt via Usage. Unknown target states yield Usage listing all state names. A disallowed transition yields `Error::Refused` naming the allowed successors or `terminal`; a verdict that does not stand yields `Refused` with `verdict_errors` joined by `; `. In `rust/gsd-run/src/main.rs`, parse failure and Usage errors exit 2, Refused exits 3, and stdout write errors in `say` are ignored.

`Store::evidence` maps an object containing `command` and no `artefact` to passed only when `exit_code` is the integer 0; an object with `artefact` and no `command` maps to present only when the path exists, resolves inside the repo, and is not the repo itself; all other shapes are `Invalid`. `Store::facts` sets `declared` only when the tool exists and its legs (verification `playbooks`, `artefacts`, and `ww_task` if truthy) contain the verdict's `leg`, and `passed` only when `result` equals `"pass"`. `Store::state_path` refuses resolved paths outside `<​repo>/.gsd/`. `transition` persists via a temporary file created with mode `0600`, synced, then renamed; on terminal targets it releases the tool's `active.json` claim on a best-effort basis. `redact::scrub` applies eight matchers in fixed order for up to 10 passes and returns `[redacted:unstable]` if replacements still occur after the tenth pass.

## Connections

All modules use `serde_json::Value` as the record and verdict representation. `rust/gsd-run/src/store.rs` depends on `kernel` for decisions, `pyfmt` for output and error rendering, and `redact` for notes and stored verdicts, plus Unix file locking and permissions extensions. `rust/gsd-run/src/pyfmt.rs` depends on `serde` and `serde_json`'s formatter traits. `rust/gsd-run/src/redact.rs` depends only on `serde_json`. `rust/gsd-run/src/main.rs` reads the verdict file and registry from the filesystem; without `--registry` it derives the registry solely from the executable's own `rust/target` ancestry as `omp-plugin/registry/tools.json`.

## Review notes

When changing `rust/gsd-run/src/kernel.rs`, check variant order in `State` and `State::next`: `request_line` encodes states as `b'0' + state as u8`, and refusal messages join `next` in order. Check `Evidence::code` bytes (`c`, `f`, `a`, `m`, `i`) against `request_line`'s per-check pairs. When changing `rust/gsd-run/src/store.rs`, check `resolve` and `state_path` together, `exit_code_is_zero`'s rejection of non-integer numbers, `scrub_verdict`'s restoration of artefact paths after scrubbing, and the claim-release and atomic-write paths. When changing `rust/gsd-run/src/redact.rs`, check matcher order, preceding-byte boundary guards, minimum lengths, and the 10-pass cutoff. When changing `rust/gsd-run/src/pyfmt.rs`, check the `\u{7f}` escape threshold, quote selection in `repr_bytes`, and the `printable` exclusion ranges. When changing `rust/gsd-run/src/main.rs`, check that global flags are accepted only before the subcommand, that `--to`, `--verdict`, and `--note` are accepted only for `transition`, and that exit codes 2, 3, and the target state's code remain distinct.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
