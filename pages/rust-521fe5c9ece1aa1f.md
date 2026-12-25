<!-- openwiki:v1 {"module":"rust","sourcesHash":"8fde79280cf367dd12addcb52af46fdd5a6f629095a5d63c31425a13b98b82be","sourceSha":"5e8c9fdc8ff952efd0c896918803b2aca10e5afb","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/store.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This Rust code implements the `gsd-run` run-state engine: deciding state transitions from verdict facts, persisting run records, and formatting output compatibly with the Python caller.

## Interface

`rust/gsd-run/src/lib.rs` exports three public modules: `kernel`, `pyfmt`, and `store`.

`rust/gsd-run/src/kernel.rs` exports `State` with `ALL`, `name`, `parse`, `next`, `terminal`, `allows`, and `exit_code`; `Evidence` with `ALL`, `holds`, and `code`; `Facts` with fields `declared`, `passed`, `checks` and method `stands`; plus functions `decide` and `request_line`. `State::ALL` is ordered `Selected`, `Running`, `Verifying`, `ParkedHitl`, `Done`, `Blocked`, `Failed`. Within the shown sources, `store.rs` calls `decide`, `State::parse`, `State::next`, and `Facts`; `request_line` has no caller in the shown sources.

`rust/gsd-run/src/store.rs` exports `STATE_ROOT` (`.gsd`), `Error` with variants `Refused` and `Usage`, `Result<​T>`, and `Store` with `open`, `transition`, `resume`, and `facts`. `rust/gsd-run/src/main.rs` calls `Store::open`, `Store::transition`, and `Store::resume`; both `resume` and `status` commands call `Store::resume`.

`rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`. `main.rs` uses `dumps` and `str_of`; `store.rs` uses `dumps`, `repr`, and `repr_str`.

`rust/gsd-run/src/main.rs` provides the binary entry point `main`, argument parsing via `parse`, and exit codes `0`, `2`, `3`, or `4` via the value returned from `run`.

## Contracts

`State::next` defines the transition table: `Selected` → `Running|Blocked|Failed|ParkedHitl`; `Running` → `Verifying|Blocked|Failed|ParkedHitl`; `Verifying` → `Done|Running|Blocked|Failed`; `ParkedHitl` → `Running|Blocked|Failed`; `Done`, `Blocked`, and `Failed` have no successors. `terminal` is true only for `Done`, `Blocked`, and `Failed`.

`decide` requires `source.allows(target)` and, when target is `Done`, `facts.stands()`. `Facts::stands` requires `declared` true, `passed` true, a non-empty `checks` list, and every check named with evidence that holds. `Evidence::holds` is true only for `CommandPassed` and `ArtefactPresent`.

`State::exit_code` returns `4` for `Done`, `3` for `Blocked` and `ParkedHitl`, and `0` otherwise. `main` returns `2` when argument parsing fails or `Error::Usage` is produced, `3` for `Error::Refused`, and otherwise the code returned by `run`. `Store::transition` returns `target.exit_code()` on success; the `resume`/`status` path in `main` returns `0` on success.

In `store.rs`, `state_path` refuses resolved paths outside `<​repo>/.gsd/`. `find` searches `<​repo>/.gsd/*/runs/<​run_id>.json`, sorts candidates, and returns `Error::Usage` for zero matches, multiple matches, invalid JSON, or a non-object record. `transition` returns `Error::Usage` for an unknown target state and `Error::Refused` for disallowed moves or a `Done` move without standing facts; on success it updates `status`, appends a `transitions` entry with `seq`, `from`, `to`, `at`, and `note`, persists the record, and releases the active claim for terminal states. `persist` recomputes the destination from the record's `tool` and `run_id` fields. `atomic_write` writes to a new temporary file with mode `0o600`, syncs it, renames it over the target, and removes the temporary file on error.

`Evidence` classification in `store.rs` treats evidence as `Invalid` unless it is an object containing exactly one of a `command` key or an `artefact` key: a command passes only when `exit_code` is an integer `0`, and an artefact counts only when it is a string path that exists, resolves inside the repo, and is not the repo root itself.

`pyfmt::dumps` emits JSON with two-space indent and escapes characters at or above U+007F as `\uXXXX` UTF-16 units; `dumps` panics via `expect` if serialisation or UTF-8 conversion fails. `repr` maps `null`/`true`/`false` to `None`/`True`/`False`, and `repr_bytes` uses double quotes only when the bytes contain `'` and not `"`, escaping invalid UTF-8 bytes as `\udcXX`.

## Connections

`store.rs` depends on `kernel` for `Evidence`, `Facts`, `State`, and `decide`, and on `pyfmt` for record serialisation and error-message formatting. `main.rs` depends on `store` (`Store`, `Error`) and `pyfmt`, reads the verdict file and registry from disk, and derives the default registry path from `current_exe` via `checkout_of`, requiring `omp-plugin/registry/tools.json` under the checkout two ancestors above the `rust/target` directory; a missing file produces `Error::Usage`. `Store::open` reads the registry file and requires a top-level `tools` array. `Store` reads and writes run records under `<​repo>/.gsd/`, reads tool declarations from the registry for verdict checks, and touches `<​repo>/.gsd/<​tool>/active.json` when releasing claims.

## Review notes

Check changes to `State` discriminants or `ALL` order against `request_line`, which encodes states as `b'0' + state as u8`, and against `State::parse`, which matches on `name`. Check changes to `State::next` against `decide`, `transition` refusal messages, `resume`'s `next_allowed`, and the kernel tests. Check changes to `Facts::stands`, `Store::facts`, and `Store::verdict_errors` together, since the standing check and the refusal wording are implemented separately. Check changes to `pyfmt` functions against persisted record bytes (`Store::persist` writes `pyfmt::dumps` output) and against error strings built with `repr`/`repr_str` in `store.rs`. Check changes to `store.rs` path handling against `state_path`, `artefact_exists`, and `resolve`, which jointly constrain where records and artefacts may live.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/store.rs`
