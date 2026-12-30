<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/19)","sourcesHash":"383abc9519dd3776d32a4158ecb82d0da18d9fe351d912a2ca7c74211c4f790b","sourceSha":"3608f77ebe407c65effe45a58608131cb5a4d829","sources":["omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py"]} -->
# omp-plugin/scripts (3/19)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides two standalone command-line utilities for deterministic, read-only checks over a repository tree: a pattern gate for production code and a metadata inventory of files.

## Interface

`omp-plugin/scripts/code_quality.py` exports `main(argv)`, `scan(targets)`, `check_python(path, text)`, `check_web(path, text)`, and the `Violation(path, lineno, rule, message)` named tuple. `main` is the CLI entry point under `__main__`; with no path arguments it scans `DEFAULT_TARGETS` (`core_app` and `omp-plugin/scripts` relative to the repository root derived from `__file__`), and `--self-test` runs `_run_self_test()` instead. `scan` returns `(file_count, violations)` and dispatches each discovered file by suffix to `check_python` or `check_web`. `check_python` returns violations sorted by `(lineno, rule)`; `check_web` returns them in line order.

`omp-plugin/scripts/codebase_inventory.py` exports `CODES`, `inventory(root)`, and `main(argv)`. `main` requires `--root DIR` (or `--self-test`), prints the `inventory` result as JSON with `indent=2, sort_keys=[redacted], and is the CLI entry point under `__main__`. `inventory` returns a dict with keys `by_ext`, `files`, `findings`, `submodules`, `symlinks`, and `totals`. `CODES` is the closed tuple of finding codes: `broken_symlink`, `symlink_escaping_root`, `symlink_loop`, `unreadable_dir`, `unreadable_file`, `unsupported_file_type`.

## Contracts

In `omp-plugin/scripts/code_quality.py`, Python rules enforced by AST inspection are `bare-except`, `swallowed-exception` (only `Exception`/`BaseException` handlers whose body is solely `pass`/`continue`/`...`), `mutable-default`, `eval-exec`, `shell-true` (literal `shell=True` only), `open-without-encoding` (text mode only; binary mode and non-constant modes are skipped), `path-text-without-encoding`, `assert-in-product`, `unsafe-deserialization`, `unsafe-yaml-load`, and `insecure-tempfile`; a `SyntaxError` becomes a single `parse-error` violation. The deserialization, yaml, and tempfile rules resolve dotted names only through import and assignment aliases visible at the call site (`_collect_alias_scopes`, `_aliases_at`, `_resolve_dotted`), respecting scope and definition order, with reassignment invalidating aliases and no literal fallback by spelling. `yaml.load` passes only when its Loader (keyword, second positional, or `**` mapping) resolves by canonical name into `_SAFE_YAML_LOADERS`. Web rules in `_WEB_RULES` are regex-based per line: `dom-html-sink` and `js-eval`. An allowlist marker suppresses only the named rule(s), only when found in a real comment on the offending line or the line before; Python markers are collected via `tokenize` comments, web markers via `_web_comment_text`, which skips string literals. There is no path-based allowlist. Exit codes: `0` when no violations, `1` when any exist, `2` on missing path or `OSError`/`UnicodeDecodeError`. `_iter_files` raises `FileNotFoundError` for missing targets, keeps only `.py`/`.js`/`.html`, skips `__pycache__` and `.git` parts, and returns a sorted deduplicated list.

In `omp-plugin/scripts/codebase_inventory.py`, `inventory` reads only `stat` sizes, never file contents. Directories named `.git` are pruned at any depth; a non-root child directory containing a `.git` file is recorded in `submodules` and not descended. `ext` is the single lowercased suffix or `""`. Symlinked directories are never followed: internal ones go to `symlinks`, ones resolving outside the resolved root produce `symlink_escaping_root`, and ones resolving to the current directory or an ancestor produce `symlink_loop`; symlinks to files inside the root are recorded under the link path with the target size; unresolvable or nonexistent targets produce `symlink_loop` or `broken_symlink`. Non-regular, non-directory entries produce `unsupported_file_type`; `scandir`/`stat` `OSError`s produce `unreadable_dir`/`unreadable_file`. Files, findings, submodules, and symlinks are all sorted before return, making output deterministic. Exit codes: `0` with no findings, `1` when findings exist (JSON still printed to stdout), `2` for usage errors, with the invalid-root error JSON printed to stderr only.

## Connections

Both files use only the standard library and no network. `omp-plugin/scripts/code_quality.py` depends on `argparse`, `ast`, `re`, `sys`, `tempfile`, `tokenize`, and `pathlib`; its self-test writes fixtures under a `TemporaryDirectory` and calls `check_python`, `check_web`, and `scan` directly. `omp-plugin/scripts/codebase_inventory.py` depends on `argparse`, `json`, `os`, `sys`, `tempfile`, and `pathlib`, plus `subprocess` used only in `_self_test` to invoke the script itself via `sys.executable` and check exit codes and stdout JSON. Neither file imports the other, nor any project module.

## Review notes

When changing `omp-plugin/scripts/code_quality.py`, check alias-resolution scope/order edge cases (function versus class scope, defaults evaluated in the enclosing scope, conditional `may` merges, dict/container indirection) against the seeded cases in `_run_self_test`, including duck-typed parameters that must not be flagged and reassignments that must invalidate. Verify allowlist markers remain rule-specific and limited to the same or previous line, and that new rules are added to both the checker and the self-test seed text. When changing `omp-plugin/scripts/codebase_inventory.py`, check symlink classification order (escape before ancestor before listing), the submodule `.git`-file rule, `.git` pruning, sorting of every emitted list, and the `0`/`1`/`2` exit-code split, using the fixture expectations in `_self_test` for exact file, `by_ext`, and totals values.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
