<!-- openwiki:v1 {"module":"rust/gsd/src (1/3)","sourcesHash":"709089692012e9da838a6ed9aea233297d8a53803e51aa19aee9f1739b43191d","sourceSha":"b89e5b139f05a64b7c537a737e01499b8e488b06","sources":["rust/gsd/src/ai_spec_check.rs","rust/gsd/src/args.rs","rust/gsd/src/bench_claim_check.rs","rust/gsd/src/cli_agent_lint.rs","rust/gsd/src/codebase_inventory.rs","rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (1/3)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This is the Rust port layer for the `gsd` subcommands in `rust/gsd/src`, reimplementing Python scripts with matching stdout bytes and exit codes.

## Interface

`rust/gsd/src/main.rs` dispatches the first argv token (as raw bytes) to `run(arguments: &[&[u8]]) -> ExitCode` in each subcommand module, or prints top-level help for `-h`/`--help`, or `usage_error` for an unknown or missing subcommand. `rust/gsd/src/lib.rs` declares the modules; only the sources shown here are described. `rust/gsd/src/ai_spec_check.rs:run`, `rust/gsd/src/bench_claim_check.rs:run`, `rust/gsd/src/cli_agent_lint.rs:run`, `rust/gsd/src/codebase_inventory.rs:run`, `rust/gsd/src/cursor_sdk_scan.rs:run`, `rust/gsd/src/docs_ingest_inventory.rs:run`, and `rust/gsd/src/harness_drift.rs:run` each take `--help`/`-h` via `rust/gsd/src/args.rs`. `rust/gsd/src/args.rs` exports `Spec`, `Parsed`, `parse`, `parse_checked`, `print`, `print_bytes`, `help`, `warn`, `printable`, `usage_error`, `is_value`, `split_attached`, and constants `FAILED = 1`, `USAGE = 2`. `rust/gsd/src/files.rs` exports `pure`, `join`, `parent`, `name`, `sorted_names`, `normpath`, `resolve`, `stat`, `is_dir`, `is_file`, and `walk`. `rust/gsd/src/codebase_inventory.rs:extension` is `pub(crate)` and shared by the bench, cursor, and docs modules.

## Contracts

`rust/gsd/src/args.rs:parse_checked` mirrors `argparse` with `allow_abbrev=False`: attached `name=value`, `-h` with trailing letters (except `=`) returns help, unknown arguments are deferred so a later `--help` still wins, a flag given a value errors `takes no value`, and a value option whose next token names an option errors `expected one argument`. `print`/`print_bytes` return exit 1 on stdout write failure; `warn` ignores stderr failure. `printable` replaces ASCII control bytes with `?` in error messages.

`rust/gsd/src/ai_spec_check.rs` reports nine canonical sections matched by normalized heading containment, records a section present only if its body has a non-heading non-blank line, and takes evaluation claims from the first table's first two cells or else bullets. Claim status is `unchecked` with no review, `missing` with no matching review row, `implemented-evidenced` only for a `covered` row whose finding names a path token resolving to a file under the repo root, otherwise `implemented-unproven`. A missing or unreadable spec prints `spec_present: false` and exits 1; an unreadable eval review exits 2.

`rust/gsd/src/bench_claim_check.rs` requires non-empty `--claims` and `--root` (last value wins, empty treated as absent), a directory root, an existing claims file, and at least one claim. JSON is chosen by `.json` suffix; text claims come from bullet, numbered, or `Claim:` lines, else every non-heading line. `backed` returns true only when the encoded evidence path resolves under the resolved root and `is_file`; any unproven claim exits 1, malformed or missing input exits 2, and JSON nested too deeply exits 1.

`rust/gsd/src/cli_agent_lint.rs` reads `--input`/`--help-file` files in option-declaration order, or stdin when no target was read and stdin is not a terminal. A target is JSON only if its stripped text starts with `{`; it must supply `argv_help_text`, `help_text`, or `help_texts`, and `exit_codes` must be integers in `0..255`. Five missing-pattern rules report `warning`; an interactive-default line that contains none of the seven negations reports the sole `blocker`, `cli/interactive-default`. Any blocker exits 1.

`rust/gsd/src/codebase_inventory.rs` requires `--root` naming a directory, skips `.git` directories, records directories containing a `.git` file as submodules without descending, and never follows directory symlinks. Findings include `unreadable_dir`, `unreadable_file`, `unsupported_file_type`, `broken_symlink`, `symlink_loop`, and `symlink_escaping_root`; any finding exits 1, a non-directory root exits 2, other read failures exit 1.

`rust/gsd/src/cursor_sdk_scan.rs` scans only `.ts`/`.js`/`.mjs` sources that import `@​cursor/sdk` in unmasked code, and emits `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/cloud-without-workspace`, and `sdk/unhandled-stream-error`. It always exits 0 on a completed scan; input errors exit 2 and too-deep JSON or an unencodable output path exits 1.

`rust/gsd/src/docs_ingest_inventory.rs` requires at least one `--root`, deduplicates documents by resolved path across roots, and inventories `.md`, `.markdown`, `.mdx`, `.txt`, and `.rst` files. SHA-256 is over raw bytes; a UTF-8 decode failure keeps byte count and digest but counts the document unreadable. A relative link is broken when its percent-decoded, fragment- and query-stripped target does not exist; external, scheme, protocol-relative, and anchor-only links are never broken. Broken links or unreadable files exit 1; missing roots or zero documents exit 2.

`rust/gsd/src/harness_drift.rs` inventories every `SKILL.md` under `skills/` and every file under `agents/` in both trees, compares SHA-256 digests, and prints `only_in_source`, `only_in_mirror`, `changed`, and `counts`. Drift does not change the exit code; only an unreadable path exits 1. Empty option values are treated as unset and fall back to defaults under the resolved repo.

`rust/gsd/src/files.rs:stat` maps `NotFound`, `NotADirectory`, and `ELOOP` to `None` and propagates other errors with the path. `resolve` walks path parts itself, caches followed links, detects loops, and keeps non-existent tail parts by name. `pure` collapses empty and `.` parts and preserves exactly two leading slashes; `walk` lists but does not descend into symlinked directories and errors if a directory listing fails partway.

## Connections

All shown subcommands depend on `rust/gsd/src/args.rs` for parsing and output, on `pyjson` for JSON emission/parsing, on `pytext` for Python-compatible decoding, whitespace, and line handling, and on `rust/gsd/src/files.rs` for path semantics. `rust/gsd/src/codebase_inventory.rs` also uses `gsd_run::pyfmt` and `pyjson`. `rust/gsd/src/bench_claim_check.rs`, `rust/gsd/src/cli_agent_lint.rs`, `rust/gsd/src/cursor_sdk_scan.rs`, and `rust/gsd/src/docs_ingest_inventory.rs` use the `regex` crate with `LazyLock` patterns; `rust/gsd/src/codebase_inventory.rs`, `rust/gsd/src/docs_ingest_inventory.rs`, and `rust/gsd/src/harness_drift.rs` use `sha2`. Strings are carried as `Vec<​u32>` code points in several modules to preserve Python ordering and lone surrogates from JSON or filenames.

## Review notes

Check byte-level Python parity first: heading, bullet, table, and path-token edge cases in `rust/gsd/src/ai_spec_check.rs` tests; evidence-label precedence in `rust/gsd/src/bench_claim_check.rs`; Python `\b` and case-insensitive `i` (including `İ`/`ı`) handling in the regex modules; masking of strings, comments, and template literals in `rust/gsd/src/cursor_sdk_scan.rs`. Verify exit-code mapping for each error path (`Stop::Unusable` to 2, `Stop::Failed` to 1, report-printed-but-failing to 1), last-value-wins option handling, symlink loop and escape behaviour through `rust/gsd/src/files.rs:resolve`, and Python code-point sort order wherever `Vec<​u32>` keys are introduced.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/ai_spec_check.rs`
- `rust/gsd/src/args.rs`
- `rust/gsd/src/bench_claim_check.rs`
- `rust/gsd/src/cli_agent_lint.rs`
- `rust/gsd/src/codebase_inventory.rs`
- `rust/gsd/src/cursor_sdk_scan.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/main.rs`
