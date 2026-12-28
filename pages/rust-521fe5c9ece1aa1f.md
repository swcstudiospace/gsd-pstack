<!-- openwiki:v1 {"module":"rust","sourcesHash":"5504adfd86db745eb0d7776524a61026b9924be3e60969d4f536c650492ab0dd","sourceSha":"eea697b9601b8f51ac77dcf3c41f41ee0cf1019e","sources":["rust/gsd-run/src/kernel.rs","rust/gsd-run/src/lib.rs","rust/gsd-run/src/main.rs","rust/gsd-run/src/pyfmt.rs","rust/gsd-run/src/redact.rs","rust/gsd-run/src/store.rs"]} -->
# rust

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This Rust module implements the `gsd-run` binary and library for recording run-state transitions, judging completion verdicts, and formatting and redacting their output.

## Interface

- `rust/gsd-run/src/lib.rs` exports `kernel`, `pyfmt`, `redact`, and `store`.
- `rust/gsd-run/src/kernel.rs` exports `State` (`Selected`, `Running`, `Verifying`, `ParkedHitl`, `Done`, `Blocked`, `Failed`), `Evidence` (`CommandPassed`, `CommandFailed`, `ArtefactPresent`, `ArtefactMissing`, `Invalid`), `Facts { declared, passed, checks }`, `State::ALL/name/parse/next/terminal/allows/exit_code`, `Evidence::ALL/holds/code`, `Facts::stands`, `decide(source, target, facts)`, and `request_line(source, target, facts)`. `rust/gsd-run/src/store.rs` calls `decide`, `allows`, `next`, `terminal`, and `exit_code`; no caller of `request_line` appears in the given source.
- `rust/gsd-run/src/store.rs` exports `STATE_ROOT`, `Error::{Refused, Usage}`, `Result<​T>`, and `Store::open/transition/resume/facts`. `rust/gsd-run/src/main.rs` calls `Store::open`, `Store::transition`, and `Store::resume`.
- `rust/gsd-run/src/pyfmt.rs` exports `dumps`, `repr`, `repr_str`, `repr_bytes`, and `str_of`, used by `rust/gsd-run/src/store.rs` and `rust/gsd-run/src/main.rs`. `rust/gsd-run/src/redact.rs` exports `scrub` and `scrub_value`, used for notes and stored verdicts in `rust/gsd-run/src/store.rs`.
- `rust/gsd-run/src/main.rs` provides the `transition`, `resume`, and `status` commands; `status` takes the same code path as `resume`. Global `--repo` and `--registry` must precede the command; `--to`, `--verdict`, and `--note` are accepted only for `transition`; `--json` is accepted only after the command and without `=value`.

## Contracts

- Transitions in `rust/gsd-run/src/kernel.rs` are fixed by `State::next`: `Selected→{Running, Blocked, Failed, ParkedHitl}`, `Running→{Verifying, Blocked, Failed, ParkedHitl}`, `Verifying→{Done, Running, Blocked, Failed}`, `ParkedHitl→{Running, Blocked, Failed}`; `Done`, `Blocked`, and `Failed` have no outgoing moves and are terminal. `decide` additionally requires `Facts::stands` for `Done`: `declared && passed`, at least one check, and every check named with holding evidence (`CommandPassed` or `ArtefactPresent`). `State::exit_code` returns `4` for `Done`, `3` for `Blocked`/`ParkedHitl`, else `0`.
- `request_line` encodes source and target as `b'0' + discriminant`, then `declared`/`passed` as `0`/`1`, then per check a named flag and evidence code (`c`, `f`, `a`, `m`, `i`), with no newline.
- `Store::open` in `rust/gsd-run/src/store.rs` returns `Error::Usage` when the registry is unreadable, is not valid JSON, or has no `tools` array. `find` searches `.gsd/*/runs/<​run_id>.json`: zero matches and multiple matches are `Usage`; a single record must be a JSON object with a known `status`, a `transitions` array of objects, string `tool` and `run_id`, and `run_id`/`tool` matching its path, otherwise it is reported corrupt as `Usage`. Run IDs must match `[A-Za-z0-9][A-Za-z0-9._-]*`.
- `Store::transition` re-reads the record after taking an exclusive `flock` on the sibling `.lock` file opened with `O_NOFOLLOW`. A disallowed move is `Error::Refused` listing the allowed targets or `terminal`; an allowed `Done` move whose facts do not stand is `Refused` with `verdict_errors` joined by `; `. On success it sets `status`, appends `{seq, from, to, at, note}` with `seq = len + 1`, stores a scrubbed verdict for `Done`, persists, and for terminal targets best-effort rewrites the tool's `active.json` claim when its `run_id` matches. Writes go through `state_path`, which refuses resolved paths outside `<​repo>/.gsd/`, and `atomic_write`, which writes a `0600` temporary file beside the target, syncs it, and renames it over the target.
- Evidence classification in `rust/gsd-run/src/store.rs` is exact in shape: an evidence object with `command` and no `artefact` passes only when `exit_code` is the integer `0`; with `artefact` and no `command` it passes only when the path exists and resolves inside the repo and not to the repo itself; all other shapes are `Invalid`.
- `scrub` in `rust/gsd-run/src/redact.rs` applies eight matchers (`github_token`, `github_pat`, `api_key_sk`, `aws_access_key`, `slack_token`, `private_key`, `jwt`, `bearer_token`) in that order, repeating whole passes up to 10 times; if a pass still changes text after the tenth, it returns `[redacted:unstable]` instead. Replacements use `[REDACTED]`, leftmost and non-overlapping per sweep. `scrub_value` rewrites every string and object key recursively.
- `dumps` in `rust/gsd-run/src/pyfmt.rs` emits two-space pretty JSON escaping every character at or above U+007F as `\uXXXX` UTF-16 units; `repr` renders `None`/`True`/`False`, and `repr_bytes` treats invalid UTF-8 bytes as `\udcXX`.
- Exit codes in `rust/gsd-run/src/main.rs`: argument-parse failure prints usage to stderr and exits `2`; `Error::Usage` prints `ERROR: …` and exits `2`; `Error::Refused` prints `REFUSED: …` and exits `3`; success returns the transition target's exit code, or `0` for `resume`/`status`. Writes to a closed stdout are ignored in `say`.

## Connections

- `rust/gsd-run/src/store.rs` depends on `kernel` for decisions, `pyfmt` for record serialisation and error rendering, and `redact` for notes and verdicts; it reads the tools registry JSON, run records under `<​repo>/.gsd/<​tool>/runs/`, lock sidecars, and `active.json` claims, and checks artefact paths against the repo. `rust/gsd-run/src/main.rs` reads the verdict file and resolves the default registry as `omp-plugin/registry/tools.json` under the checkout two ancestors above the `rust/target` directory containing the executable. External crates used in the given source are `serde_json`, `serde`, and `libc`, plus Unix-only `std` extensions.

## Review notes

- Changing `State::next` order changes refusal message text as well as legality; changing `State` declaration order changes `request_line` bytes and `State::ALL` listings. Recheck `decide`, `exit_code`, and the three kernel unit tests together.
- In `rust/gsd-run/src/store.rs`, check that `facts` and `verdict_errors` stay consistent: `truthy` name handling, `exit_code_is_zero` rejecting `false` and `0.0`, `artefact_exists` containment, and `scrub_verdict` restoring artefact paths after scrubbing. Any new terminal state must be handled in `resume`'s `owed` match and claim release.
- In `rust/gsd-run/src/redact.rs`, pattern order, minimum lengths, preceding-character guards, and the 10-pass limit are behaviour; a matcher change needs cases for glued tokens and boundary characters like those in its tests.
- In `rust/gsd-run/src/pyfmt.rs`, the hand-listed non-printable ranges in `printable` and the `..=0xff`/`0x100..=0xffff`/above split in `repr_bytes` determine byte-exact output; extend the `dumps_matches_python` and `repr_matches_python` tests when touching them.

<!-- openwiki:generated -->

## Files

- `rust/gsd-run/src/kernel.rs`
- `rust/gsd-run/src/lib.rs`
- `rust/gsd-run/src/main.rs`
- `rust/gsd-run/src/pyfmt.rs`
- `rust/gsd-run/src/redact.rs`
- `rust/gsd-run/src/store.rs`
