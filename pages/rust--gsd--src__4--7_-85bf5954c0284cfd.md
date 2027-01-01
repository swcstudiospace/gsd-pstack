<!-- openwiki:v1 {"module":"rust/gsd/src (4/7)","sourcesHash":"5ea13b45b34eb6f06b3641843a062efc0581ab264a20e47f301a606baaae2790","sourceSha":"f43d942d9bfc840e8ab3a35be7521d3c420f9fed","sources":["rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/process.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs"]} -->
# rust/gsd/src (4/7)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part implements read-only `gsd` subcommands ported from Python scripts, together with shared helpers that reproduce Python integer, JSON, text-file, regex, and subprocess behaviour.

## Interface

- `rust/gsd/src/planning_health.rs`, `rust/gsd/src/planning_stats.rs`, `rust/gsd/src/pr_tidy_check.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`. No caller of these `run` functions is shown in the given source.
- `rust/gsd/src/process.rs` exports `pub(crate) fn capture(command: &​mut Command, limit: Duration) -> io::Result<​Option<​Output>>`. No caller is shown in the given source.
- `rust/gsd/src/pyint.rs` exports crate-visible `MOST_DIGITS`, `Number`, `number`, `parse`, `add`, `printed`, and `Int` with `read`, `negated`, and `add`. Within the given source, `planning_health.rs` and `pr_tidy_check.rs` call its parsing and addition functions.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `loads`, `member_keys`, `keys_at`, `explain`, `dumps_line`, `dumps_canonical`, and `dumps_indented`. The command modules above call `dumps` and construct `Value`; `planning_stats.rs` also calls `loads`.
- `rust/gsd/src/pyread.rs` exports crate-visible `quote`, `os_error`, `read_text`, `decode`, and `read_json`, called by `planning_health.rs` and `pr_tidy_check.rs`.
- `rust/gsd/src/pyregex.rs` exports crate-visible `Pattern::new`, `Pattern::search`, and `compiles`. No caller is shown in the given source.
- `rust/gsd/src/progress_report.rs` additionally exports crate-visible `blocker_bullets` and `read`.

## Contracts

- Each command module parses arguments through `args::parse` or `args::parse_checked`, returns help or a usage error from that layer, and otherwise prints a JSON report to stdout. A successful print is converted to `args::FAILED` when the report contains issues, findings, blockers, or dangling references, depending on the module.
- Local `Stop` enums (or `Failed` in `pstack_docs_check.rs`) separate errors mapped to `args::USAGE` from errors mapped to `args::FAILED`; `run` writes the message via `args::warn` and returns the corresponding code.
- Reports sort issues or findings before serialising. `planning_health.rs` sorts by `code`, `path`, then `detail`; `planning_stats.rs` and `pr_tidy_check.rs` sort their tuples; `progress_report.rs` sorts blocker strings; `pstack_docs_check.rs` sorts by `id`, `path`, then `detail`.
- `pyint.rs` rejects integers with more than `MOST_DIGITS` (4300) digits, normalises leading zeros and `-0`, and orders `Number` by digit count then digits. `pyjson.rs` rejects nesting deeper than `MAX_DEPTH` (990) and integer literals over 4300 digits, keeps duplicate object keys' last value, and represents strings as `Vec<​u32>` code points.
- `pyregex.rs` returns `None` for patterns it does not translate, including backreferences, look-around, inline flags, `\b` outside syntax-only checks, and repetitions above 1000. `Pattern::search` also returns `None` when the text contained surrogates and the pattern names U+FFFD or a range covering surrogates.
- `process.rs` returns `Ok(None)` after killing and waiting for a child that has not finished both pipes and exited before the deadline; pipe read errors after spawn propagate through the channel receivers.

## Connections

- The command modules depend on `crate::args` for parsing, help, printing, and exit-code constants; on `crate::files` for path joining, stat, directory, and walking helpers; on `crate::pytext` for decoding and character classes; and on `crate::pyjson` for output. `planning_stats.rs` and `progress_report.rs` also depend on `crate::roadmap`; `planning_health.rs` and `pr_tidy_check.rs` depend on `crate::pyread` and `crate::pyint`.
- `pstack_docs_check.rs` and `pyregex.rs` depend on the external `regex` crate; `pyread.rs` uses it for a fixed unprintable-character pattern.
- All modules use only `std` otherwise, notably `std::fs`, `std::path`, `std::process`, and, in `process.rs`, threads and `std::sync::mpsc`.

## Review notes

- Check any change to parsing in `pyint.rs`, `pyjson.rs`, or `pyregex.rs` against the digit, depth, surrogate, and word-boundary cases asserted in their `#[cfg(test)]` modules, since several command modules share these helpers.
- Check changes to counting or classification logic against the file's own tests: heading and checkbox edge cases in `planning_health.rs` and `progress_report.rs`, date boundaries in `planning_stats.rs`, case-insensitive marker and path classification in `pr_tidy_check.rs`, and claim, number, command, and model extraction in `pstack_docs_check.rs`.
- In `process.rs`, check that both stdout and stderr drain threads, the 1 ms wait loop, and the kill path still behave when a child closes one pipe but not the other, or exits after the deadline.
- Where a helper returns `None` or an empty collection for unreadable input, verify the calling module still emits the intended issue rather than treating absence as success.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/planning_health.rs`
- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/process.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
