<!-- openwiki:v1 {"module":"rust","sourcesHash":"76b618d3bce2b67d2e1225b094b9e215ac1a49fa56cbc99409affa51d1ca1521","sourceSha":"d207e524466f8204d3759013e1c6db1a1b37d57d","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This crate is the Rust implementation of the Core run engine, covering run-state decisions, run records under `.gsd/`, secret redaction, and Python-compatible output formatting in `rust/gsd-run/src/lib.rs`.

## Interface

`rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, `redact`, and `store`; `rust/gsd-run/src/main.rs` is the `gsd-run` binary exposing `transition`, `resume`, and `status` subcommands with `--repo`, `--registry`, `--run`, `--to`, `--verdict`, `--note`, and `--json` arguments.

`rust/gsd-run/src/kernel.rs` exports `State` (seven variants with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, `exit_code`), `Evidence` (five variants with `ALL`, `holds`, `code`), `Facts` (`declared`, `passed`, `checks`, `stands`), `decide`, and `request_line`, the latter encoding a decision query as bytes for the Rattle kernel.

`rust/gsd-run/src/store.rs` exports `Store`, `Error` (`Refused`, `Usage`), `Result`, `STATE_ROOT`, `Store::open`, `Store::transition`, `Store::resume`, and `Store::facts`; `transition` returns an exit code and JSON payload, `resume` returns the status payload also used by `status` in `rust/gsd-run/src/main.rs`.

`rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`. `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`.

## Contracts

`State::next` in `rust/gsd-run/src/kernel.rs` defines allowed moves: `Selected` and `Running` to `Verifying`, `Blocked`, `Failed`, or `ParkedHitl` (plus `Running` from `Selected`); `Verifying` to `Done`, `Running`, `Blocked`, `Failed`; `ParkedHitl` to `Running`, `Blocked`, `Failed`; terminal states (`Done`, `Blocked`, `Failed`) to none. `decide` additionally requires `Facts::stands` for `Done`: `declared` and `passed` true, `checks` non-empty, every check named and its evidence holding (`CommandPassed` or `ArtefactPresent`).

`Evidence` in `rust/gsd-run/src/store.rs` is `Invalid` unless evidence is exactly a command (pass iff `exit_code` is integer `0`) or exactly an `artefact` naming an existing path inside the resolved repository and not the repository root. `Store::state_path` refuses resolved paths outside `<​repo>/.gsd/` with `Error::Refused`. `Store::find` errors `Usage` on missing, ambiguous, or non-object/corrupt records; `transition` errors `Usage` on unknown target state and `Refused` with the allowed list or joined verdict errors on disallowed or incomplete moves. On success it inserts status (and verdict for `Done`), appends a `transitions` entry, persists via `atomic_write` (temporary file, sync, rename, mode `0o600`), releases the tool claim on terminal states, and returns `State::exit_code` (`4` for `Done`, `3` for `Blocked`/`ParkedHitl`, else `0`).

`rust/gsd-run/src/main.rs` maps `Refused` to exit `3`, `Usage` and parse failure to exit `2`, and ignores stdout write errors in `say`. `default_registry` derives `omp-plugin/registry/tools.json` only from the checkout containing the executable under `rust/target`.

`scrub` in `rust/gsd-run/src/redact.rs` applies eight matchers in fixed order, repeating sweeps up to ten times; if text still changes it returns `[redacted:unstable]`, otherwise replacements use `[REDACTED]`. `scrub_value` recurses over strings, array items, and object keys and values.

## Connections

`rust/gsd-run/src/store.rs` depends on `kernel` for decisions and on `pyfmt` for record serialisation and error rendering; `rust/gsd-run/src/main.rs` depends on `store` and `pyfmt`. External crates used are `serde_json` and `serde`. Inputs are the tool registry JSON (`tools` array), verdict JSON files, and run records at `.gsd/<​tool>/runs/<​run_id>.json` with `active.json` claims. `kernel::request_line` mirrors the Rattle kernel request format; `pyfmt` and `redact` mirror Python `json.dumps`/`repr`/`str` and `core_contract` patterns respectively, per the module docs in each file.

## Review notes

Check any change to `State::next` ordering, `exit_code`, or `Facts::stands` against the parity tests named in `rust/gsd-run/src/kernel.rs` and the unit tests for terminal immobility and per-check evidence. Check `verdict_errors` wording and `legs` construction (playbooks, artefacts, `ww_task`) together, since `facts` and error messages derive from the same registry data. Check `resolve` and `artefact_exists` for symlink and `..` handling, `atomic_write` cleanup on failure, and `release_claim` locking. Check `pyfmt::printable` code-point ranges and `AsciiPretty` escaping against Python behaviour, and each `redact` matcher boundary (preceding-character classes, minimum lengths, AWS keys truncated to 20 bytes, JWT extra segments, bearer case-folded letters) when patterns change.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
