<!-- openwiki:v1 {"module":"rust/gsd/src (3/4)","sourcesHash":"0d010661aa6bf2122e8cfd1c059f336145c735d6637259458abd42208e9e45a4","sourceSha":"919ee10b1affb7fb622ec0cd8b0fb1bb1221ff3c","sources":["rust/gsd/src/planning_stats.rs","rust/gsd/src/pr_tidy_check.rs","rust/gsd/src/progress_report.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/4)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This slice implements five read-only `gsd` subcommands over planning, PR, documentation, and skill trees, plus shared helpers that reproduce Python text, integer, JSON, and regex behaviour.

## Interface

- `rust/gsd/src/planning_stats.rs`, `rust/gsd/src/pr_tidy_check.rs`, `rust/gsd/src/progress_report.rs`, `rust/gsd/src/pstack_docs_check.rs`, and `rust/gsd/src/verification_map_check.rs` each export `run(arguments: &[&[u8]]) -> ExitCode`; no caller of these functions appears in this slice. Each parses arguments through `args::parse` — `pr_tidy_check.rs` uses `args::parse_checked` — and prints one JSON value via `pyjson::dumps` and `args::print`.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `loads`, `dumps`, `dumps_unicode`, `dumps_line`, and `explain`. `Value::Object` stores keys in a `BTreeMap<​Vec<​u32>, Value>`; `Value::Ordered` preserves insertion order.
- `rust/gsd/src/pyint.rs` exports crate-internal `MOST_DIGITS`, `Number` as `(usize, String)`, `number`, `parse`, `add`, and `printed`.
- `rust/gsd/src/pyread.rs` exports crate-internal `quote`, `read_text`, and `read_json`; `rust/gsd/src/pyregex.rs` exports crate-internal `Pattern::new` and `Pattern::search`.
- `rust/gsd/src/pytext.rs` exports `decode` and crate-internal `space!`, `start!`, `end!`, `is_word`, `is_decimal`, `newer_case`, `upper`, `lower`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, and `universal_newlines`.
- `rust/gsd/src/roadmap.rs` exports crate-internal `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `plan_names`, `summary_name`, `Directory`, and re-exports `Number`, `number`, and `printed` from `pyint.rs`.

## Contracts

- Command exit behaviour is consistent: help and successful clean output return success, findings or blockers return `args::FAILED` only when printing succeeded, `Stop::Unusable` maps to `args::USAGE`, and `Stop::Failed` maps to `args::FAILED`. `planning_stats.rs` treats any non-empty findings list as failure; `pr_tidy_check.rs` fails only on blocker findings, not warnings; `progress_report.rs` and `pstack_docs_check.rs` fail on any blocker or finding; `verification_map_check.rs` fails when any entry has a missing item and errors when no `SKILL.md` entries exist.
- `planning_stats.rs` requires a non-empty `--root` that is a directory, sorts findings by code, path, then detail, and returns `git: null` and `timeline: null` for absent commits data or an absent/empty planning tree. Commit dates accept strings or numeric timestamps; out-of-range years and timestamps produce `Unusable` or `Failed` depending on the path.
- `pr_tidy_check.rs` requires `--input`, defaults `--max-files` to 20 and `--max-diff` to 400, rejects negative ceilings, missing fields, empty paths, negative or non-integer `added`/`deleted`, and counts whose digit length exceeds the limit in `pyint.rs`.
- `pyjson.rs` rejects a leading BOM, trailing data, malformed escapes, control characters in strings, integers over 4300 digits, and nesting beyond depth 990 as `TooDeep`. Duplicate object keys keep the last value.
- `pyint.rs` accepts surrounding whitespace, an optional sign, single underscores between digit groups, and decimal digits from any script; `-0` is normalised to non-negative zero. Numbers are stored without leading zeros so tuple ordering matches integer ordering.
- `pyregex.rs` returns `None` from `Pattern::new` for unsupported constructs — including lookahead, backreferences, `\b`, `\x` escapes, possessive repeats, and repeats over 1000 — and returns `None` from `search` when the text contains surrogates and the pattern could distinguish U+FFFD from a surrogate.

## Connections

- All five commands depend on `crate::args` for parsing, help, printable paths, warnings, and exit codes, and on `crate::files` for `pure`, `join`, directory checks, and tree walking.
- `planning_stats.rs`, `progress_report.rs`, and `verification_map_check.rs` depend on `roadmap.rs` for `ROADMAP.md`/`STATE.md` parsing, phase directories, plan names, and summary names; `planning_stats.rs` also uses `pyjson.rs` directly to load a commits file.
- `pr_tidy_check.rs` depends on `pyint.rs` for arbitrary-size counts and on `pyread.rs` for fixture loading; `pstack_docs_check.rs` depends on the external `regex` crate with lazily compiled fixed patterns.
- `pyread.rs`, `pyregex.rs`, and `roadmap.rs` all build on `pytext.rs` for surrogate-aware decoding, Unicode whitespace, word and digit classification, and newline normalisation.

## Review notes

- Check any change to `Stop` mappings, `args::print` failure handling, or the `printed == SUCCESS` guard, since these determine whether findings exit 0, 1, or 2.
- Check sorting changes carefully: findings in `planning_stats.rs` sort by `(code, path, detail)`, `pstack_docs_check.rs` sorts `Finding` by field declaration order, and `pyjson.rs` object output follows `BTreeMap` code-point key order rather than insertion order unless `Value::Ordered` is used.
- Check Unicode edge cases in `pytext.rs`, `pyjson.rs`, and `pyregex.rs` together: lone surrogates are carried as `Vec<​u32>` code points, replaced with U+FFFD only at specific boundaries, and several case-folding paths special-case characters whose casing differs between Rust and older Python versions.
- Check timestamp and digit-limit changes in `planning_stats.rs` and `pyint.rs` against both the integer and float paths, since range failures are split between `Unusable` and `Failed`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/planning_stats.rs`
- `rust/gsd/src/pr_tidy_check.rs`
- `rust/gsd/src/progress_report.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
