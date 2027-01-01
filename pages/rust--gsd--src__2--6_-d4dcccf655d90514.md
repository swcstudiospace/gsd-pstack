<!-- openwiki:v1 {"module":"rust/gsd/src (2/6)","sourcesHash":"08bfe921d328ce36b8ffe43c4f5bb6d707c51c92980a04a0d77b504bcd0eac27","sourceSha":"3272e97df103c9e6509f45168f1078a2166f213a","sources":["rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/handoff_packet.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/lifecycle_next.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (2/6)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of `rust/gsd/src` implements several `gsd` subcommands as Rust ports, plus shared path handling used across the crate.

## Interface

- `rust/gsd/src/main.rs` dispatches the first argument byte-for-byte to a subcommand `run` function, returns `args::help(HELP)` for `-h`/`--help`, and returns a usage error for unknown or missing subcommands.
- `rust/gsd/src/lib.rs` declares the public modules `cursor_sdk_scan`, `docs_ingest_inventory`, `handoff_packet`, `harness_drift`, `lifecycle_next`, and `files`, alongside other modules not described here.
- `rust/gsd/src/cursor_sdk_scan.rs`: `pub fn run(arguments: &[&[u8]]) -> ExitCode` implements `gsd cursor-sdk-scan` with `--root DIR` and `--input FILE`.
- `rust/gsd/src/docs_ingest_inventory.rs`: `pub fn run` implements `gsd docs-ingest-inventory` with repeatable `--root`.
- `rust/gsd/src/handoff_packet.rs`: `pub fn run` implements `gsd handoff-packet` with an optional positional path, `--root`/`--repo`, `--phase N`, `--json`, and `--dry-run` in its parser spec.
- `rust/gsd/src/harness_drift.rs`: `pub fn run` implements `gsd harness-drift` with `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, and `--json`.
- `rust/gsd/src/lifecycle_next.rs`: `pub fn run` implements `gsd lifecycle-next` with `--root`, `--phase`, `--subcommand`, `--registry`, and `--apply`; it also exposes `observe` and `select` as `pub(crate)` for crate-internal use.
- `rust/gsd/src/files.rs` exports `resolve`, `is_dir`, `is_file`, and `walk` publicly, and `pure`, `join`, `parent`, `name`, `normpath`, `stat`, `sorted_names`, `make_dirs`, `locked`, `atomic_write`, and `plugin_dir` as `pub(crate)`.

## Contracts

- Argument parse failures route through `args::usage_error`; `--self-test` is rejected as Python-only in `handoff_packet` and `lifecycle_next`, and listed under `python_only` in the `args::Spec` users.
- `cursor_sdk_scan` reads sources from `--input`, from `--root`, or from stdin, rejects terminal stdin without input selection, requires JSON sources shaped as an array of `{path, text}` objects or an object with a `sources` array, and only scans paths whose suffix logic matches `.ts`, `.js`, or `.mjs`. Findings are emitted only for files where `imports_sdk` finds an SDK import outside masked strings/comments, and findings sort by file, line, id, summary, then severity.
- `cursor_sdk_scan` masks strings and comments byte-for-byte in length while preserving newlines and template `${...}` code; several checks run on masked text, and report writing fails when a path cannot be encoded under the locale rule in `run`.
- `docs_ingest_inventory` requires at least one `--root`, errors when a root does not exist or no documents are found, gathers `.md`, `.markdown`, `.mdx`, `.txt`, and `.rst` files, deduplicates by resolved path, sorts documents by decoded path code points, records byte count and SHA-256 before UTF-8 decoding, and returns failure after printing when broken links or unreadable files were counted.
- Its broken-link check ignores empty, anchor-only, protocol-relative, and scheme-qualified targets, strips fragment/query, percent-decodes with `unquote`, and rebases absolute decoded paths under the document root.
- `handoff_packet` reads `STATE.md` plus Markdown files under numbered phase folders, classifies headings into goal/completed/remaining/decisions/blockers by substring rules, deduplicates list items per list in first-seen order, treats an empty goal, empty completed/remaining/decisions, no artifacts, or structural errors as incomplete, and maps incomplete packets to failure after printing.
- `harness_drift` inventories only `SKILL.md` under `skills/` and all files under `agents/`, compares SHA-256 digests, and reports `only_in_source`, `only_in_mirror`, `changed`, and counts; unreadable inventory or digest paths map to failure in `report`.
- `lifecycle_next` computes an input hash from the canonical JSON of observation, requested phase, and subcommand. Integrity findings take precedence over blockers, diagnostic subcommands in `DIAGNOSTIC` can run despite findings or blockers, unknown subcommands and non-positive or unknown phases produce error decisions, and `--apply` appends only when decision code is not usage failure and the last log record does not match on `input_hash` and `subcommand`.
- `lifecycle_next` apply refuses symlinked `.gsd`, `_dispatch`, or log paths, checks the resolved dispatch directory, creates directories, takes `files::locked`, and writes through `files::atomic_write` with mode `0o600`.
- `files::stat` maps not-found, not-a-directory, and link-loop errors to `None`, and returns other metadata errors with the path. `files::walk` skips unreadable directories but returns an error for a failed directory entry.

## Connections

- All shown subcommands depend on `crate::args` for parsing/printing and `crate::pyjson` for JSON output; `cursor_sdk_scan`, `docs_ingest_inventory`, and `handoff_packet` also use `crate::pytext`.
- `cursor_sdk_scan` depends on `crate::codebase_inventory::extension`, `crate::files`, `regex`, and `std::sync::LazyLock` for compiled patterns.
- `docs_ingest_inventory` depends on `regex`, `sha2`, `crate::files`, and `crate::codebase_inventory::extension`.
- `handoff_packet` depends on `crate::argparse`, `crate::files`, `crate::pyint`, `crate::pyread`, `crate::pytext`, and `crate::roadmap`.
- `harness_drift` depends on `crate::files`, `crate::pytext`, and `sha2`.
- `lifecycle_next` depends on `crate::argparse`, `crate::files`, `crate::progress_report`, `crate::pyint`, `crate::pyjson`, `crate::pyread`, `crate::pytext`, `crate::roadmap`, and `sha2`.

## Review notes

- Check regex changes against both the pattern text and the word-boundary helpers `words`, `opens_a_word`, and `closes_a_word` in `cursor_sdk_scan`; the patterns assume matches start with an ASCII letter.
- Check `mask` changes against byte offsets: later checks use masked spans to index original text, especially `cloud_without_workspace`, `resumes_nothing`, and stream `.catch(` detection.
- Compare traversal rules per command before changing `files`: `cursor_sdk_scan` skips `.git` and `node_modules`, `docs_ingest_inventory` skips dot-directories, and both treat symlinked directories as not followed through `entry.file_type()` checks.
- In `files`, review `pure`, `join`, `parent`, and `normpath` together; slash handling distinguishes `/`, `//`, and `///`, and `resolve` has explicit loop handling tied to `LINK_LOOP`.
- For `lifecycle_next --apply`, review `is_symlink`, `files::resolve`, `make_dirs`, `locked`, and `atomic_write` as one write path, including the dedupe comparison in `apply` and sequence handling in `last_record`.

<!-- openwiki:generated -->

## Files

- `rust/gsd/src/cursor_sdk_scan.rs`
- `rust/gsd/src/docs_ingest_inventory.rs`
- `rust/gsd/src/files.rs`
- `rust/gsd/src/handoff_packet.rs`
- `rust/gsd/src/harness_drift.rs`
- `rust/gsd/src/lib.rs`
- `rust/gsd/src/lifecycle_next.rs`
- `rust/gsd/src/main.rs`
