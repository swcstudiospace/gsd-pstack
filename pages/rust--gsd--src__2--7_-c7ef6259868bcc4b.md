<!-- openwiki:v1 {"module":"rust/gsd/src (2/7)","sourcesHash":"0daa996c01334ac73da24ba6d936b05673aa439f72e18469806a747bdc504c44","sourceSha":"f43d942d9bfc840e8ab3a35be7521d3c420f9fed","sources":["rust/gsd/src/cursor_sdk_scan.rs","rust/gsd/src/docs_ingest_inventory.rs","rust/gsd/src/files.rs","rust/gsd/src/handoff_packet.rs","rust/gsd/src/harness_drift.rs","rust/gsd/src/lib.rs","rust/gsd/src/lifecycle_next.rs","rust/gsd/src/main.rs"]} -->
# rust/gsd/src (2/7)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This slice implements four read-only reporting commands and one state-selecting command over directory trees, plus the shared filesystem layer they use.

## Interface (exported names and what calls them)

- `rust/gsd/src/main.rs`: `main()` dispatches the first argument byte-for-byte to `run(rest)` in each named module; `-h`/`--help` prints the subcommand list, an unknown name or no argument goes through `args::usage_error`/usage exit. `rust/gsd/src/lib.rs` declares these as `pub mod`s and keeps `argparse`, `pyint`, `pyread`, `pyregex`, `pytime`, `roadmap` and others private.
- `rust/gsd/src/cursor_sdk_scan.rs`: `pub fn run(&[&[u8]]) -> ExitCode`; accepts `--root DIR`, `--input FILE`/`-`, or stdin JSON. Prints one JSON object `{counts:{by_id}, findings[]}` with `file`, `id`, `line`, `severity`, `summary`.
- `rust/gsd/src/docs_ingest_inventory.rs`: `run` requires repeatable `--root`; prints `{documents, counts}` where each document has `bytes`, `sha256`, `headings`, `links[{broken,target}]`, `path`.
- `rust/gsd/src/handoff_packet.rs`: `run` takes positional `path` or `--root`/`--repo` (mutually exclusive), `--phase N`, `--json`, `--dry-run`; prints `{goal, completed, remaining, decisions, artifacts, blockers}`.
- `rust/gsd/src/harness_drift.rs`: `run` takes `--repo`, `--source-root`/`--source`, `--mirror-root`/`--mirror`, `--json`; prints `{only_in_source, only_in_mirror, changed[{path,source_sha256,mirror_sha256}], counts}`.
- `rust/gsd/src/lifecycle_next.rs`: `run` takes `--root`, `--phase`, `--subcommand`, `--registry`, `--apply`; also exposes `pub(crate)` `observe`, `select`, `Observation`, `Decision`, `Failed` for other crate code. `rust/gsd/src/files.rs` provides `pub(crate)` `pure`, `parent`, `join`, `name`, `stat`, `make_dirs`, `locked`, `atomic_write`, `sorted_names`, `normpath` and `pub` `resolve`, `is_dir`, `is_file`, `walk`, called throughout this slice.

## Contracts (invariants and failure behaviour the code enforces)

- Exit codes: `cursor_sdk_scan` returns 0 on a completed scan and 2 via `Stop::Unusable` for unreadable/malformed input, missing root, non-file sources or stdin misuse, with `Stop::Failed` for over-deep JSON or an unwritable path. `docs_ingest_inventory` returns 2 with no `--root` or no documents, 1 if any link is broken or file unreadable, else 0. `handoff_packet` returns 1 when the packet is incomplete or printing fails, 2 for usage errors and a non-directory root. `harness_drift` returns 1 naming the path when a root, walk or digest read fails. `lifecycle_next` returns 2 for unknown subcommand/phase and usage errors, 1 for `diagnose`/`await_hitl` decisions, 0 for `run`/`noop`.
- `cursor_sdk_scan` scans only `.ts`/`.js`/`.mjs` suffixes, skips `.git` and `node_modules`, does not follow symlinked directories, and emits no finding for a file whose masked text does not import `@​cursor/sdk` outside strings/comments. It emits the four ids `sdk/auth-missing`, `sdk/resume-without-id`, `sdk/cloud-without-workspace` (all `error`) and `sdk/unhandled-stream-error` (`warning`), sorted by `(file, line, id, summary, severity)`. `mask` preserves byte length and newlines.
- `docs_ingest_inventory` treats `.md`, `.markdown`, `.mdx`, `.txt`, `.rst` as documents, deduplicates by resolved path, counts an unreadable or non-UTF-8 file with `bytes`/`sha256` defaults retained, and marks a relative link broken only when it lacks a scheme, `//` prefix and `#`-only form and its percent-decoded target does not exist.
- `handoff_packet` is complete only when there are no structural errors, a non-empty goal, non-empty `completed`/`remaining`/`decisions` lists and at least one artifact; missing items and structural problems are appended to `blockers`.
- `harness_drift` inventories only `SKILL.md` under `skills/` and every file under `agents/`, comparing SHA-256 digests; drift itself still exits 0.
- `lifecycle_next` validates subcommand names against the registry and phases against the roadmap, refuses to write through symlinked `.gsd`, `_dispatch` or log paths, deduplicates `--apply` appends by equal `input_hash` and `subcommand`, and writes the log with mode `0o600`. `files::stat` returns `None` only for not-found, not-a-directory or link-loop errors and propagates other errors; `files::atomic_write` uses an unpredictable `create_new` temporary file and renames it.

## Connections (what it depends on)

All five commands depend on `crate::args` for exit codes, help and output, and on `crate::pyjson`/`crate::pytext` for JSON values and Python-style text handling. `cursor_sdk_scan` and `docs_ingest_inventory` use `crate::codebase_inventory::extension` and `regex`; `docs_ingest_inventory` and `harness_drift` use `sha2`. `handoff_packet` and `lifecycle_next` use `crate::argparse`, `crate::pyint`, `crate::roadmap`; `lifecycle_next` also reads `crate::progress_report` and `crate::pyread`. Everything path-related goes through `rust/gsd/src/files.rs`, which relies only on `std` and `crate::pytext`.

## Review notes (what to check when it changes)

- Check changes to `mask`, `imports_sdk`, `words` and the `LazyLock` regexes in `cursor_sdk_scan.rs` against both raw and masked offsets, since findings mix positions from each. Some pattern definitions were redacted in the source given here, so their matching behaviour cannot be confirmed from it.
- Check ordering: several outputs sort by `Vec<​u32>` code points rather than by path bytes, and `docs_ingest_inventory` sorts walk entries by decoded name; changes there alter output order.
- Check that `--json` and `--dry-run` in `handoff_packet` and `--json` in `harness_drift` are parsed but never consulted in the shown `run` bodies, so behaviour changes there need explicit wiring.
- Check symlink and permission cases in `collect`, `documents_below`, `Inventory::of` and `files::stat`/`resolve`, where a change can silently shorten a report instead of failing it.
- Check `lifecycle_next::apply` for dedup, `seq` parsing and the resolved-dispatch-inside-root test before any change to where records are written.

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
