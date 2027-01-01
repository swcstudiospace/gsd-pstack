<!-- openwiki:v1 {"module":"rust/gsd/src (4/6)","sourcesHash":"5ea13b45b34eb6f06b3641843a062efc0581ab264a20e47f301a606baaae2790","sourceSha":"3272e97df103c9e6509f45168f1078a2166f213a","sources":["rust/gsd/src/planning_health.rs","rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/process.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs"]} -->
# rust/gsd/src (4/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This group implements several `gsd` checking and reporting subcommands plus shared helpers that reproduce Python parsing, JSON, integer, and process behaviour.

## Interface

- `rust/gsd/src/planning_health.rs`, `rust/gsd/src/planning_stats.rs`, `rust/gsd/src/pr_tidy_check.rs`, `rust/gsd/src/progress_report.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`; within the given source, each `run` parses arguments itself and calls local `report`, `compute`, `check`, or `target` functions. No external caller is shown.
- `rust/gsd/src/progress_report.rs` also exports `pub(crate) fn blocker_bullets` and `pub(crate) fn read`.
- `rust/gsd/src/process.rs` exports `pub(crate) fn capture(command: &​mut Command, limit: Duration) -> io::Result<​Option<​Output>>`. No caller is shown in the given source.
- `rust/gsd/src/pyint.rs` exports `Number`, `Int`, `MOST_DIGITS`, `number`, `parse`, `add`, and `printed` at `pub(crate)` visibility.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `loads`, `member_keys`, `keys_at`, `explain`, `dumps_line`, `dumps_canonical`, and `dumps_indented`.
- `rust/gsd/src/pyread.rs` exports `quote`, `os_error`, `read_text`, `decode`, and `read_json` at `pub(crate)` visibility.
- `rust/gsd/src/pyregex.rs` exports `Pattern::new`, `Pattern::search`, and `compiles` at `pub(crate)` visibility.

## Contracts

- Command modules map local errors to exit behaviour: usage or malformed input produces code `2`, traced failure produces code `1`, and a successful print is replaced by code `1` when issues, findings, blockers, or blocker findings are present.
- `rust/gsd/src/planning_health.rs` sorts issues by code, path, then detail; cross-checks roadmap and directories only when the roadmap is trusted and the phase listing is complete; and counts `missing_state_ref` issues separately as `dangling_refs`. Explicit planning paths that are not directories produce its usage-error variant, while some unreadable filesystem states and oversized phase numbers produce its failure variant.
- `rust/gsd/src/planning_stats.rs` requires a non-empty `--root` naming a directory, validates the commits file shape, sorts findings, and computes phase, plan, requirement, timeline, and git objects. Out-of-range timestamp handling can produce either its usage-error or failure variant depending on the path taken.
- `rust/gsd/src/pr_tidy_check.rs` validates fixture fields in order, rejects negative or non-integer change counts, compares file count and summed added plus deleted lines against ceilings as arbitrary-size integers, and separates warnings from blockers; only blockers make `blocked` true.
- `rust/gsd/src/progress_report.rs` derives completed, in-progress, next-action, and blocker lists from roadmap, state, and phase directories. Missing roadmap or state files add blockers instead of aborting.
- `rust/gsd/src/pstack_docs_check.rs` sorts findings by identifier, path, then detail, aggregates counts by identifier, and returns its failure type for filesystem lookup failures and some unrecognised count claims.
- `rust/gsd/src/process.rs` returns `Ok(None)` after killing and waiting for a child when pipe closure or child exit misses the deadline; spawn and drain setup errors propagate as `io::Error`.
- `rust/gsd/src/pyint.rs` represents non-negative numbers as digit count plus digits without leading zeros, rejects inputs over 4300 digits, and makes negative zero non-negative.
- `rust/gsd/src/pyjson.rs` rejects a leading BOM, returns `LoadError::TooDeep` beyond depth 990, stores object entries in a `BTreeMap`, and keeps integer text as written except that `-0` becomes `0`.
- `rust/gsd/src/pyregex.rs` returns `None` for patterns or searches it cannot represent exactly, including surrogate-sensitive searches where the pattern names the replacement character or a surrogate range.

## Connections

- The command modules depend on `crate::args` for parsing, help, usage errors, printing, and warnings.
- `rust/gsd/src/planning_health.rs` depends on `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, and `crate::pytext`.
- `rust/gsd/src/planning_stats.rs` and `rust/gsd/src/progress_report.rs` depend on `crate::files`, `crate::pyjson`, `crate::pytext`, and `crate::roadmap`; `rust/gsd/src/planning_stats.rs` also uses Unix metadata extensions.
- `rust/gsd/src/pr_tidy_check.rs` depends on `crate::files`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, and `crate::pytext`.
- `rust/gsd/src/pstack_docs_check.rs` depends on `crate::files`, `crate::pyjson`, `crate::pytext`, and the external `regex` crate.
- `rust/gsd/src/pyread.rs` depends on `crate::pyjson`, `crate::pytext`, and `regex`; `rust/gsd/src/pyint.rs` depends on `crate::pyjson` and `crate::pytext`.

## Review notes

- Check exit-code changes against all three outcomes: successful print, successful print with findings, and failed print.
- Check Unicode handling as code points, including surrogates in paths and JSON strings, Unicode digits and spaces in integers, and case handling in document checks.
- Check arbitrary-size integer paths for the 4300-digit limits, leading zeros, negative zero, and ordering by digit count before lexicographic digit order.
- Check gating conditions that suppress checks, especially roadmap trust, phase-list completeness, containment resolution, and ceilings evaluated as integers rather than native machine counts.
- Check sorting before output, since `Issue`, `Finding`, findings tuples, blockers, and JSON object keys have externally visible order.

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
