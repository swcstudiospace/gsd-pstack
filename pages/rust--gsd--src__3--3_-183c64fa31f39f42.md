<!-- openwiki:v1 {"module":"rust/gsd/src (3/3)","sourcesHash":"989fb1a3e89a2b1a336fa16a3c31cd516fd91bb2d6ad66971cd177f382588872","sourceSha":"09b8b051c4c0c4e8fdf30c12da0b884d3bf1700a","sources":["rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyint.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyread.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs","rust/gsd/src/roadmap.rs","rust/gsd/src/verification_map_check.rs"]} -->
# rust/gsd/src (3/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase ports two read-only documentation and skill-tree checks to Rust, together with shared helpers that reproduce Python text, integer, JSON, regular-expression, file-reading, and roadmap-parsing behaviour.

## Interface

`rust/gsd/src/pstack_docs_check.rs` exposes `run(arguments: &[&[u8]]) -> ExitCode`, accepting `--root` and printing a JSON report with `counts.by_id` and sorted `findings`. `rust/gsd/src/verification_map_check.rs` also exposes `run` with `--root`, printing `entries` and `gaps` for each skill's trigger, evidence rule, and done check. `rust/gsd/src/pyjson.rs` provides `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `dumps_line`, `loads`, and `explain`. `rust/gsd/src/pyint.rs` provides the `Number` type plus `number`, `parse`, `add`, and `printed`. `rust/gsd/src/pytext.rs` provides `decode`, `encode`, `digit`, `is_word`, `is_decimal`, `is_space`, `strip`, `strip_points`, `lines`, `from_stdin`, `forgiving_locale`, and `universal_newlines`. `rust/gsd/src/pyread.rs` provides `quote`, `read_text`, and `read_json` within the crate. `rust/gsd/src/pyregex.rs` provides `Pattern::new` and `Pattern::search` within the crate. `rust/gsd/src/roadmap.rs` re-exports `Number`, `number`, and `printed`, and provides `phase`, `heading`, `heading_phase`, `item`, `checkbox`, `named_phase`, `directory_digits`, `planning`, `parse`, `phase_directories`, `plan_names`, and `summary_name`.

## Contracts

`rust/gsd/src/pstack_docs_check.rs` rejects a missing or empty `--root` and a non-directory root as usage errors; an inaccessible path produces a failure exit. A missing `pstack` tree yields one `missing_pstack_tree` finding instead of an error. Its checks emit identifiers including `count_claim_mismatch`, `unknown_slash_command`, `renamed_slash_command`, `dangling_link`, `dangling_anchor`, `unknown_agent`, `unknown_model`, and `model_prose_mismatch`. A count exceeding 4300 digits makes `check` fail rather than produce findings.

`rust/gsd/src/verification_map_check.rs` distinguishes usage failures, such as no `SKILL.md` entries, from lookup failures. Unreadable or non-UTF-8 skill files are treated as empty text. Entry order is by decoded skill name, with a stable sort preserving filename order within one directory.

`rust/gsd/src/pyjson.rs` limits nesting to depth 990 and integers to 4300 digits, rejects a leading BOM and trailing data, and keeps the last value for duplicate object keys. `rust/gsd/src/pyint.rs` rejects integers over 4300 digits and forms such as `1__0`, `_1`, and `1_`, while accepting single underscores between digit groups, signs, surrounding whitespace, and non-ASCII decimal digits. `rust/gsd/src/pyregex.rs` returns `None` for unsupported patterns instead of approximating them, and `search` returns `None` when surrogates make a match ambiguous. `rust/gsd/src/roadmap.rs` returns `None` from `parse` when any phase number exceeds the integer limit.

## Connections

Both check modules depend on `args`, `files`, `pyjson`, and `pytext` from the same crate; `rust/gsd/src/pstack_docs_check.rs` additionally uses `regex` and `LazyLock` for its fixed patterns. `rust/gsd/src/pyread.rs` depends on `pyjson` and `pytext` to format Python-style read and decode errors. `rust/gsd/src/roadmap.rs` depends on `files`, `pytext`, and `pyint`. `rust/gsd/src/pyint.rs` depends on `pyjson` for its printed representation and on `pytext` for digit and whitespace rules.

## Review notes

Check fixed regexes in `rust/gsd/src/pstack_docs_check.rs`, which panic via `expect` if invalid, and its manual emulation of Python word boundaries in `claims` and `model_ids`. Verify that name sorting still follows decoded code points so surrogate-escaped filenames order as Python strings do. When Python-compatibility limits change, check the separate 4300-digit constants in `rust/gsd/src/pstack_docs_check.rs`, `rust/gsd/src/pyint.rs`, and `rust/gsd/src/pyjson.rs` together. For `rust/gsd/src/pyregex.rs`, confirm newly accepted syntax still matches Python exactly or stays rejected. For heading changes, check fence handling and duplicate-anchor numbering in `rust/gsd/src/pstack_docs_check.rs`, and the bare-`#` heading behaviour in `rust/gsd/src/verification_map_check.rs`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyint.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyread.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
- `rust/gsd/src/roadmap.rs`
- `rust/gsd/src/verification_map_check.rs`
