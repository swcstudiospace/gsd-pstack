<!-- openwiki:v1 {"module":"rust/gsd/src (2/2)","sourcesHash":"6220e598f0cf9ec805ffab82ebd0ad71356ffdee44945b18a2356e6635691c3a","sourceSha":"a1e993188be03c9be4c59a124e376dae1d5d807e","sources":["rust/gsd/src/marketplace_inventory.rs","rust/gsd/src/new_plugin_pr_check.rs","rust/gsd/src/nyquist_gap_audit.rs","rust/gsd/src/pstack_docs_check.rs","rust/gsd/src/pyjson.rs","rust/gsd/src/pyregex.rs","rust/gsd/src/pytext.rs"]} -->
# rust/gsd/src (2/2)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part implements four read-only `gsd` subcommands and the Python-compatible JSON, text, and regex helpers they share.

## Interface

`rust/gsd/src/marketplace_inventory.rs`, `rust/gsd/src/new_plugin_pr_check.rs`, `rust/gsd/src/nyquist_gap_audit.rs`, and `rust/gsd/src/pstack_docs_check.rs` each export `pub fn run(arguments: &[&[u8]]) -> ExitCode`. No caller is shown in these sources. Within them, `run` parses arguments, prints JSON to stdout via `args::print`, or writes an error via `args::warn`.

`rust/gsd/src/pyjson.rs` exports `Value`, `Loaded`, `LoadError`, `loads`, `explain`, `dumps`, `dumps_unicode`, and `dumps_line`; the four subcommands use these for parsing and sorted, indented output. `rust/gsd/src/pyregex.rs` exports crate-visible `Pattern::new` and `Pattern::search`, used only by `rust/gsd/src/marketplace_inventory.rs` for schema patterns. `rust/gsd/src/pytext.rs` exports `decode` publicly and crate-visible helpers (`encode`, `strip_points`, `universal_newlines`, `is_word`, `is_decimal`, `digit`, `strip`, `lines`, `from_stdin`, `forgiving_locale`, plus `space`/`start`/`end` macros) used across the subcommands.

## Contracts

All subcommands share exit codes: `0` success, `1` findings or failure, `2` usage error, delegated to `args::USAGE`/`args::FAILED`. Internal `Stop`/`Failed` enums map unsupported or traceback-equivalent cases to `1` or `2` per file; printing failure overrides success.

`rust/gsd/src/marketplace_inventory.rs` requires non-empty `--root` naming a directory, adjusts a trailing `.cursor-plugin` root to its parent, loads `schemas/marketplace.schema.json` and `schemas/plugin.schema.json` when present as JSON objects (otherwise embedded `MARKETPLACE_SCHEMA`/`PLUGIN_SCHEMA`, recording a note), validates `.cursor-plugin/marketplace.json` and each local plugin's `.cursor-plugin/plugin.json`, rejects sources escaping the root after resolution, treats `http:​//`, `https:​//`, `git@​`, `ssh:​//` sources as remote, and reports duplicates, missing manifests, name mismatches, and orphan top-level directories. Rows sort and deduplicate errors; `invalid > 0` yields `1`.

`rust/gsd/src/new_plugin_pr_check.rs` accepts exactly one of positional `fixture`, `--fixture-file`, or `--fixture-json` (`-` reads stdin), requires a JSON object with string `name`/`source`, string-list `files`, and object `manifest`, then emits ordered `reasons`: invalid name, `source != third_party/<​name>`, disallowed or blocked paths, missing manifest listing, manifest name mismatch, `logo`/`mcpServers` escaping the folder, `mcpServers` files not added, inline servers with `command` or non-`https:​//` `url`, and case-insensitive existing `third_party/<​name>` under `--root`. Empty reasons yield `qualifies: true` and `0`, otherwise `1`; malformed input yields `2`.

`rust/gsd/src/nyquist_gap_audit.rs` requires `--phase-dir`; it extracts requirement ids matching its hyphenated/numbered pattern from `*PLAN.MD`/`*REQUIREMENTS.MD` files, classifies other files by suffix as validation (`VALIDATION`/`VERIFICATION`) or execution (`SUMMARY`/`UAT`), and marks each id `covered`, `unproven`, or `gap` by word-boundary mentions. `0` only when checks are non-empty and gaps are empty.

`rust/gsd/src/pstack_docs_check.rs` requires `--root`, resolves the `pstack` directory directly or as the root itself, and compares `README.md` plus `docs/guide/*.md` against on-disk skills, playbooks, and agents for count claims, slash commands, links/anchors, `subagent_type` values, and model names, plus README inventory links. Empty findings yield `0`, otherwise `1`.

`rust/gsd/src/pyjson.rs` represents strings as `Vec<​u32>` code points, integers as decimal strings, rejects a leading BOM, enforces `MAX_DEPTH = 990` (`TooDeep`) and `MAX_DIGITS = 4300`, accepts `NaN`/`Infinity`, and merges high/low surrogate escapes. `rust/gsd/src/pyregex.rs` returns `None` for patterns it cannot translate exactly, and `None` from `search` when surrogates meet a pattern naming U+FFFD or spanning surrogates. `rust/gsd/src/pytext.rs` decodes invalid UTF-8 bytes as `0xDC00 + byte` and encodes only those surrogates back to bytes.

## Connections

The subcommands depend on `crate::args` for parsing, help, printing, and exit codes, and on `crate::files` (`join`, `normpath`, `parent`, `pure`, `is_file`, `is_dir`, `resolve`, `stat`) for path handling. `rust/gsd/src/marketplace_inventory.rs` additionally uses `regex` for `repr` escaping; `rust/gsd/src/pstack_docs_check.rs` uses `regex` directly for document patterns. All read the filesystem with `std::fs` and never write files in the shown code.

## Review notes

Check exit-code mapping when adding a `Stop` variant, since `Unsupported`/`Unusable` maps to `2` while `Failed` maps to `1`. Preserve `Vec<​u32>` string handling and BTreeMap ordering, which determine sort order, deduplication, and equality. Verify depth increments in the schema validator and JSON reader against `MAX_DEPTH`, duplicate-key and surrogate-pair handling in `rust/gsd/src/pyjson.rs`, and any new regex construct in `rust/gsd/src/pyregex.rs` returning `None` rather than an approximate match. For path changes, re-check root-escape, `./`/`../`, backslash, and dotfile handling in each subcommand separately, as each implements it independently.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/marketplace_inventory.rs`
- `rust/gsd/src/new_plugin_pr_check.rs`
- `rust/gsd/src/nyquist_gap_audit.rs`
- `rust/gsd/src/pstack_docs_check.rs`
- `rust/gsd/src/pyjson.rs`
- `rust/gsd/src/pyregex.rs`
- `rust/gsd/src/pytext.rs`
