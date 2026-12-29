<!-- openwiki:v1 {"module":"rust/gsd/src (2/2)","sourcesHash":"ee653f4f585a712d7bd61157b7c6a68726392e63e36ba6ac0f1bd83890096266","sourceSha":"76fe687de5a4fdc43b6a96d634757724ad06eff0","sources":["rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd/src (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides the `gsd pstack-docs-check` command and the Python-compatible JSON and text primitives it uses to compare documentation against a filesystem tree.

## Interface

- `rust/gsd/src/pstack_docs_check.rs` exports `run(arguments: &[&[u8]]) -> ExitCode`. Its `SPEC` accepts the `--root` value, declares `--self-test` as `python_only`, and declares no flags or operand.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `dumps`, `dumps_unicode`, `loads`, and `dumps_line`; `Value::text`, `Value::count`, and `Value::object` construct values.
- `rust/gsd/src/pytext.rs` exports `decode`; its crate-visible items are the `space!`, `start!`, and `end!` macros and `is_word`, `is_decimal`, `digit`, `is_space`, `strip_points`, `encode`, `lines`, `strip`, `from_stdin`, `forgiving_locale`, and `universal_newlines`.
- Within the shown code, `run` calls `check`, builds a `pyjson::Value` report, and prints it through `args::print`; no caller of `run` is shown.

## Contracts

- `run` uses the last `--root` value; a missing or empty value, or a root that is not a directory, returns through `args::usage_error`/usage failure paths. A failed lookup or `check` failure returns `args::FAILED`. If printing succeeds and findings are non-empty, it returns `ExitCode::from(args::FAILED)`, otherwise the print result.
- Findings are sorted by `id`, then `path`, then `detail` via derived ordering on `Finding`; `report` also counts findings per `id` in a `BTreeMap`.
- A missing pstack tree produces only `missing_pstack_tree`. Missing `README.md`, unreadable guide documents, and missing setup skill produce `missing_readme`, `unreadable_doc`, and `missing_setup_skill`; other checks emit `count_claim_mismatch`, `renamed_slash_command`, `unknown_slash_command`, `dangling_link`, `dangling_anchor`, `unknown_agent`, `unknown_model`, `model_prose_mismatch`, `skill_not_in_readme`, `playbook_not_in_readme`, and `agent_not_in_readme`.
- In `rust/gsd/src/pyjson.rs`, strings and object keys are `Vec<​u32>` code points and objects are `BTreeMap`s. `loads` rejects trailing content and malformed input, returns `TooDeep` when depth exceeds `MAX_DEPTH` (990), and rejects whole numbers with more than `MAX_DIGITS` (4300) digits. `dumps` escapes non-ASCII as `\uXXXX` with surrogate pairs above `0xFFFF`; `dumps_unicode` retains other code points, including lone surrogates.
- In `rust/gsd/src/pytext.rs`, `decode` maps each invalid UTF-8 byte to `0xDC00 + byte`; `encode` maps `0xDC80..=0xDCFF` back to bytes and returns `None` for code points `char::from_u32` rejects.

## Connections

- `rust/gsd/src/pstack_docs_check.rs` depends on `crate::args` for parsing and output, `crate::files` (`join`, `normpath`, `parent`, `pure`, `is_dir`, `is_file`, `stat`) for path handling, `regex` for its patterns, and `std::fs` for reading.
- It depends on `crate::pyjson` only for the final report and on `crate::pytext` (`decode`, `digit`, `end`, `is_word`, `space`, `start`, `strip`, `universal_newlines`) for Python-like text behaviour.
- `rust/gsd/src/pytext.rs` depends on `regex` and `std::sync::LazyLock`; `rust/gsd/src/pyjson.rs` depends only on `std::collections::BTreeMap` in the shown code.

## Review notes

- Check changes to `claims`, `model_ids`, and `command` against the boundary rules: `claims` resumes at the claim end, `model_ids` skips matches preceded by a word character, and `command` rejects names carried on by `/`, `<​`, `-`, or a word character.
- Check `number` for digit scripts, hyphenated words, `MAX_DIGITS`, and saturation, and `Tree::expected` for the `skills` pair of total and non-principle counts.
- Check `resolve_pstack`, `links`, and `headings` for path normalisation, leading-slash stripping, NUL-containing candidates, fenced-code toggling, and repeated-heading suffixes.
- Check `rust/gsd/src/pyjson.rs` float and string escaping against the included tests, and `rust/gsd/src/pytext.rs` surrogate, strip, line-splitting, and locale behaviour when any encoding helper changes.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pytext.rs`
