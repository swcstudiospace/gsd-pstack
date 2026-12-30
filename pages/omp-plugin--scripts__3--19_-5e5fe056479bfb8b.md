<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/19)","sourcesHash":"fdb237d0e9c3d2827371170f67fdf1025ff460fcce5a92706b4f3df5baf7553a","sourceSha":"684ed2eacd244924684db936f6ec454eb66cced3","sources":["omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py"]} -->
# omp-plugin/scripts (3/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides two standalone command-line tools for deterministic, read-only repository checking: a production-code pattern gate and a codebase metadata inventory.

## Interface

- `omp-plugin/scripts/code_quality.py` exports `Violation`, `check_python(path, text)`, `check_web(path, text)`, `scan(targets)`, and `main(argv=None)`. Running it as a script calls `main()` through `SystemExit`. It accepts positional file or directory paths and `--self-test`; without paths it scans `core_app` and `omp-plugin/scripts` under the repository root derived from its own location. `scan()` returns the number of scanned files and the collected violations.
- `omp-plugin/scripts/codebase_inventory.py` exports `CODES` and `inventory(root)`, with `main(argv=None)` as the CLI entry point. It requires `--root DIR` unless `--self-test` is given. Its self-test invokes the script in subprocesses via `sys.executable`.
- No other callers are shown in the given sources.

## Contracts

- In `omp-plugin/scripts/code_quality.py`, Python files are checked by AST rules: `bare-except`, `swallowed-exception`, `mutable-default`, `eval-exec`, `shell-true`, `open-without-encoding`, `path-text-without-encoding`, `assert-in-product`, `unsafe-deserialization`, `unsafe-yaml-load`, and `insecure-tempfile`. JavaScript and HTML files are checked line-wise for `dom-html-sink` and `js-eval`.
- Python syntax errors produce a single `parse-error` violation for that file. Scan targets are limited to `.py`, `.js`, and `.html` files; `__pycache__` and `.git` path parts are skipped, and the resulting file list is sorted and deduplicated.
- A `# code-quality: allow[<​rule>]` comment on the offending Python line or the preceding line suppresses only the named rule or rules. Python markers are collected through `tokenize` comments; web markers use `//` or `/* ... */` comment text extracted while skipping string literals. There is no path-based suppression in the code shown.
- The `pickle`/`_pickle`/`marshal`, `yaml`, and `tempfile` rules resolve names through imports and module or function assignment aliases visible at the call site, respecting lexical scope and definition order, with reassignment invalidating an alias. An unimported root with the same spelling is not resolved. `yaml.load` passes only when its Loader resolves, through those aliases, to `yaml.SafeLoader`, `yaml.CSafeLoader`, or `yaml.BaseLoader` (including dotted `yaml.loader.*` spellings).
- `code_quality.py` exits `0` with no violations, `1` with violations, and `2` for a missing path or other `OSError`/`UnicodeDecodeError` during scanning. `--self-test` seeds every rule plus clean, allowlisted, and alias cases in a temporary directory and returns `1` on any failed expectation.
- `omp-plugin/scripts/codebase_inventory.py` returns one sorted JSON-compatible object with `by_ext`, `files`, `findings`, `submodules`, `symlinks`, and `totals`. Paths are repository-relative POSIX strings. It reads only entry metadata (`scandir`/`stat`); file contents are never opened by `inventory()`.
- Directories named `.git` are pruned at any depth. A child directory containing a `.git` file is listed in `submodules` and not descended into. A `.git` file directly in the root is inventoried as a regular file.
- Symlinks are never descended into as directories. A symlink to a file inside the root is inventoried under the link's own path and extension with the target's size. A symlink to a directory inside the root is listed in `symlinks` and not followed. Findings use only the closed `CODES` set: `broken_symlink`, `symlink_escaping_root`, `symlink_loop`, `unreadable_dir`, `unreadable_file`, and `unsupported_file_type`. Any finding still emits the partial inventory as JSON and makes `main()` return `1`; a clean inventory returns `0`. A missing or non-directory `--root` returns `2` with an error JSON object on stderr.

## Connections

- `omp-plugin/scripts/code_quality.py` depends only on the Python standard library (`argparse`, `ast`, `tokenize`, `pathlib`, `tempfile`, and related modules) and on the filesystem layout implied by `Path(__file__).resolve().parents[2]` for its default targets.
- `omp-plugin/scripts/codebase_inventory.py` depends only on the standard library (`argparse`, `json`, `os`, `pathlib`, plus `subprocess`, `sys`, and `tempfile` in its self-test) and on the directory tree passed as `--root`.

## Review notes

- For `omp-plugin/scripts/code_quality.py`, check any change to `_collect_alias_scopes` or `_aliases_at` against scope ordering, reassignment invalidation, conditional (`may`) definitions, class-scope exclusion, comprehension scopes, and default-argument resolution, since the deserialization, yaml, and tempfile rules depend on that alias replay. Verify marker changes against same-line and previous-line behaviour and per-rule specificity, and encoding changes against both keyword and positional forms in `_open_has_encoding` and `_path_text_has_encoding`.
- For `omp-plugin/scripts/codebase_inventory.py`, check symlink changes against escaping, ancestor-loop, broken, and self-referential cases, and confirm sorting of `files`, `findings`, `submodules`, `symlinks`, and `by_ext` keys is preserved. Confirm exit-code behaviour separately for clean, findings, and usage-error runs.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
