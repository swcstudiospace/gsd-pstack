<!-- openwiki:v1 {"module":"rust/gsd/src (2/2)","sourcesHash":"e094796fdc70496c3722af0cec21eeef4683c28de2a93e11240cc9158bec85b2","sourceSha":"107f4e7900d6035789dd26e09045ad2cfc7a52cd","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd/src (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase ports three read-only Python check scripts to Rust and provides shared Python-compatible JSON, regex, and text primitives for them.

## Interface

- `pub fn run(arguments: &[&[u8]]) -> ExitCode` in `rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, and `rust/gsd/src/pstack_docs_check.rs` are the public entry points; no caller of them is shown in the given source.
- `rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `loads`, `dumps`, `dumps_unicode`, `dumps_line`, and `explain`; all three command modules use its parsing or printing, with `Loaded` also used by `rust/gsd/src/marketplace_inventory.rs` for schema validation.
- `rust/gsd/src/pyregex.rs` exports crate-private `Pattern::new` and `Pattern::search`; only the validator in `rust/gsd/src/marketplace_inventory.rs` calls them.
- `rust/gsd/src/pytext.rs` exports `decode` publicly and crate-internal helpers including `encode`, `strip_points`, `universal_newlines`, `is_word`, `digit`, `lines`, `strip`, `from_stdin`, and the `space`, `start`, and `end` macros; the command modules call these for filename, stdin, and document handling.

## Contracts

- `rust/gsd/src/marketplace_inventory.rs` requires a non-empty `--root` directory, treats a trailing `.cursor-plugin` component as its parent, prints one JSON report, returns `1` when any report row has errors, `2` for usage errors and unsupported schema patterns, and `1` for internal failures. Row errors are sorted and deduplicated in `Row::new`.
- Its embedded fallback schemas are used when `schemas/marketplace.schema.json` or `schemas/plugin.schema.json` is absent, non-object, or unreadable, with a note added to the marketplace row. The bundled validator handles `$ref`, `const`, `enum`, `oneOf`, `type`, object, array, string, and numeric keywords shown in `Validator`; other schema keywords are not checked.
- `rust/gsd/src/new_plugin_pr_check.rs` accepts exactly one fixture source among positional operand, `--fixture-file`, and `--fixture-json`, reads `-` from stdin, validates required `files`, `manifest`, `name`, and `source` fields with fixed type errors, prints `qualifies` and ordered `reasons`, and returns `0` only when `reasons` is empty, `1` for listed reasons or failures, and `2` for malformed or unusable input.
- `rust/gsd/src/pstack_docs_check.rs` requires `--root`, resolves the `pstack` directory directly, as `root/pstack`, or from neighbouring markers, prints findings sorted by `Finding` with per-id counts, and returns `1` when findings exist or `2` for usage errors.
- `rust/gsd/src/pyjson.rs` represents strings as `Vec<​u32>` code points, keeps arbitrary-size integers as strings in `Loaded::Int`, rejects a leading BOM and integers over 4300 digits, accepts `NaN` and `Infinity`, and returns `LoadError::TooDeep` beyond depth 990.
- `rust/gsd/src/pyregex.rs` returns `None` from `Pattern::new` for constructs it cannot translate exactly and `None` from `search` when surrogate-bearing text could match U+FFFD ambiguously; repeats above 1000 are rejected.
- `rust/gsd/src/pytext.rs` decodes invalid UTF-8 bytes to `U+DC00 + byte`, encodes only `U+DC80..=U+DCFF` back to single bytes, and returns `None` from `encode` or `from_stdin` for other unrepresentable input.

## Connections

- All three commands depend on `crate::args` for parsing, help, printing, and exit-code constants, and on `crate::files` for path joining, normalisation, and filesystem probes.
- `rust/gsd/src/marketplace_inventory.rs` depends on `std::fs`, the `regex` crate for `UNPRINTABLE`, `crate::pyjson`, `crate::pyregex`, and `crate::pytext`.
- `rust/gsd/src/new_plugin_pr_check.rs` depends on `std::fs` and stdin via `std::io::Read`, plus `crate::files`, `crate::pyjson`, and `crate::pytext`.
- `rust/gsd/src/pstack_docs_check.rs` depends on `std::fs`, the `regex` crate, `crate::files`, `crate::pyjson::Value` and `dumps`, and `crate::pytext`.
- `rust/gsd/src/pyregex.rs` depends only on the `regex` crate besides `std`; `rust/gsd/src/pytext.rs` also uses `regex` for its word, decimal, and space checks.

## Review notes

- Check parity-sensitive changes in `rust/gsd/src/pyjson.rs`: float formatting in `float`, surrogate-pair handling in `Reader::string`, `-0` normalisation, error positions in `explain`, and sorted `BTreeMap` object keys.
- Check changes to number comparison, `NaN` equality, `repr`/`quote`, and depth limits in `rust/gsd/src/marketplace_inventory.rs`, and to unsupported-pattern handling in `rust/gsd/src/pyregex.rs`; an unsupported pattern must surface as exit `2`, not a silent pass.
- Review any change to embedded schemas or validator keywords in `rust/gsd/src/marketplace_inventory.rs` against the counts logic in `inventory`, duplicate detection, normalised sources, orphan detection, and the `inside` containment check.
- Review fixture-shape, path-escape, blocked-key, and MCP-server rules in `rust/gsd/src/new_plugin_pr_check.rs` together, since `file_reasons`, `reasons`, and `server_reasons` share `plugin_files` state and ordering.
- Review regexes, count-claim parsing, heading-anchor generation, and model checks in `rust/gsd/src/pstack_docs_check.rs` together; `CLAIM`, `PROSE`, `MODEL`, and `headings` jointly determine several finding ids.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
