<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/21)","sourcesHash":"fdb237d0e9c3d2827371170f67fdf1025ff460fcce5a92706b4f3df5baf7553a","sourceSha":"706b6fcbaddc26b22d698b16273c442eb256f662","sources":["omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py"]} -->
# omp-plugin/scripts (3/21)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase provides two standalone, standard-library-only checking tools for production code quality and repository file inventory.

## Interface

- `omp-plugin/scripts/code_quality.py` exports `Violation` (`path`, `lineno`, `rule`, `message`), `check_python(path, text)`, `check_web(path, text)`, `scan(targets)`, and `main(argv)`. Running it as a script calls `main()`; with no positional paths it scans `DEFAULT_TARGETS`, derived from `ROOT / "core_app"` and `ROOT / "omp-plugin" / "scripts"` where `ROOT` is two parents above the file. `scan()` returns `(file_count, violations)` and dispatches by suffix to `check_python()` or `check_web()`. `--self-test` calls `_run_self_test()`.
- `omp-plugin/scripts/codebase_inventory.py` exports `CODES`, `inventory(root)`, and `main(argv)`. `inventory()` returns a dict with `by_ext`, `files`, `findings`, `submodules`, `symlinks`, and `totals`. `main()` requires `--root DIR` unless `--self-test` is given and prints the inventory as sorted JSON.

## Contracts

- In `omp-plugin/scripts/code_quality.py`, `check_python()` returns a `parse-error` violation for `SyntaxError`, otherwise checks AST nodes for `bare-except`, `swallowed-exception` (only `Exception`/`BaseException` handlers whose bodies are only `pass`/`continue`/`Ellipsis`), `mutable-default`, `eval-exec`, `shell-true` (literal `shell=True`), `assert-in-product`, `open-without-encoding` (text mode only; binary mode skipped, non-constant mode skipped), `path-text-without-encoding`, `unsafe-deserialization`, `unsafe-yaml-load`, and `insecure-tempfile`. Encoding checks accept a non-`None` `encoding=` keyword or positional equivalent. `yaml.load` passes only when its Loader resolves canonically to a name in `_SAFE_YAML_LOADERS` via keyword, positional, or `**` mapping.
- Dangerous-name resolution in `omp-plugin/scripts/code_quality.py` has no literal fallback: `_resolve_dotted()` resolves roots only through import, from-import, star-import, and assignment alias events collected per lexical scope. `_aliases_at()` replays events before the call position, treats enclosing scopes outside a function/lambda boundary as unfiltered, and invalidates aliases on reassignment. Star imports use `_known_star_bindings()` with hardcoded `_STAR_IMPORT_ALL` filtering where present.
- Allow markers in `omp-plugin/scripts/code_quality.py` suppress only the named rule, only on the offending line or the line before. Python markers are read from tokenized comments; JS/HTML markers are read from comment text extracted by `_web_comment_text()`, which skips string literals. Web checks flag `dom-html-sink` assignments/`insertAdjacentHTML`/`document.write` and `js-eval` per line. Exit codes: `0` no violations, `1` violations, `2` on `FileNotFoundError`, `OSError`, or `UnicodeDecodeError`.
- In `omp-plugin/scripts/codebase_inventory.py`, `.git` directories are pruned at any depth, child directories containing a `.git` file are recorded in `submodules` and not descended, symlinked directories are never followed, and symlinks to files inside the root are inventoried under the link path with the target size. `ext` is the lowercased single suffix or `""`. Findings use only codes in `CODES`; any finding still emits JSON and makes `main()` return `1`, clean inventory returns `0`, and missing/invalid `--root` returns `2`.

## Connections

- `omp-plugin/scripts/code_quality.py` depends on `argparse`, `ast`, `re`, `sys`, `tempfile`, `tokenize`, `pathlib`, and `typing`; it reads target files as UTF-8 in `scan()`.
- `omp-plugin/scripts/codebase_inventory.py` depends on `argparse`, `json`, `os`, `subprocess`, `sys`, `tempfile`, `pathlib`, and `typing`; `inventory()` uses `os.scandir` and `stat` metadata only.

## Review notes

- For `omp-plugin/scripts/code_quality.py`, check alias scope, definition order, conditional/may assignments, dict-alias tracking, and reassignment invalidation in `_collect_alias_scopes()` and `_aliases_at()`; verify marker line offsets and rule specificity in `check_python()` and `check_web()`; and pin exit-code mapping in `main()`.
- For `omp-plugin/scripts/codebase_inventory.py`, check symlink resolution, ancestor-loop detection, escaping-root handling, `.git` pruning versus submodule detection, sorted output, and that new finding codes are added to `CODES` and sorted consistently.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
