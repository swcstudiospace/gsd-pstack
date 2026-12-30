<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/18)","sourcesHash":"383abc9519dd3776d32a4158ecb82d0da18d9fe351d912a2ca7c74211c4f790b","sourceSha":"92ab8593f92802990a0f45753c3d59662478f9b8","sources":["omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py"]} -->
# omp-plugin/scripts (3/18)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase contains two standalone Python tools: a deterministic pattern gate for production code and web assets, and a read-only directory inventory that emits JSON.

## Interface

- `omp-plugin/scripts/code_quality.py` exposes `Violation(path, lineno, rule, message)`, `check_python(path, text)`, `check_web(path, text)`, `scan(targets)`, and `main(argv=None)`. Its CLI accepts positional files or directories plus `--self-test`; with no paths it scans `core_app` and `omp-plugin/scripts` under the repository root derived from `__file__`.
- `omp-plugin/scripts/codebase_inventory.py` exposes `CODES`, `inventory(root)`, and `main(argv=None)`. Its CLI requires `--root DIR` unless `--self-test` is given, and prints the inventory as sorted, indented JSON to stdout.
- Both files run as scripts through their `__main__` guards. `code_quality.py` exits 0, 1, or 2; `codebase_inventory.py` does the same.

## Contracts

- In `omp-plugin/scripts/code_quality.py`, Python rules cover `bare-except`, `swallowed-exception` for `Exception`/`BaseException` handlers whose bodies contain only `pass`, `continue`, or `...`, `mutable-default`, `eval-exec`, literal `shell=True`, text-mode `open()` without a non-`None` encoding, `Path.read_text()`/`write_text()` without encoding, `assert-in-product`, `unsafe-deserialization`, `unsafe-yaml-load`, and `insecure-tempfile`. A `SyntaxError` becomes one `parse-error` violation.
- Deserialization, YAML, and tempfile detection resolves names through imports and assignment aliases visible at the call site, respecting scope and definition order; reassignment to a non-canonical value invalidates the alias, and a root name with no resolving import does not resolve. `yaml.load` is flagged unless its loader resolves by canonical name to an entry in `_SAFE_YAML_LOADERS`; `yaml.unsafe_load` is always flagged.
- Web rules in `omp-plugin/scripts/code_quality.py` are line-based regex checks for `dom-html-sink` and `js-eval`. A `code-quality: allow[<​rule>]` comment on the offending line or the line before suppresses only the named rule or rules; Python markers are collected from tokenized comments, and web markers are extracted after skipping string literals on the line. Directory scans include only `.py`, `.js`, and `.html` files and skip `__pycache__` and `.git` path parts; a missing target raises `FileNotFoundError`, which `main` maps to exit 2 along with `OSError` and `UnicodeDecodeError`.
- In `omp-plugin/scripts/codebase_inventory.py`, `inventory` reads only `stat` sizes and directory entries. Directories named `.git` are pruned; a child directory containing a `.git` file is listed in `submodules` and not descended. Extensions are the single lowercased suffix or `""`. Symlinked directories are never followed: internal ones are listed in `symlinks`, while findings use only the closed `CODES` set — `broken_symlink`, `symlink_escaping_root`, `symlink_loop`, `unreadable_dir`, `unreadable_file`, and `unsupported_file_type`. Findings still produce JSON output but make `main` return 1; a missing or non-directory root returns 2 with an error JSON object on stderr.

## Connections

- `omp-plugin/scripts/code_quality.py` depends on the standard library only: `argparse`, `ast`, `re`, `sys`, `tempfile`, `tokenize`, `pathlib`, and `typing`. Its alias machinery spans `_collect_alias_scopes`, `_aliases_at`, `_resolve_dotted`, `_map_from`, and hardcoded star-import tables in `_known_star_bindings`.
- `omp-plugin/scripts/codebase_inventory.py` depends on `argparse`, `json`, `os`, `sys`, `tempfile`, `pathlib`, and `typing`; `subprocess` is used only by its self-test to invoke the script itself through the CLI.

## Review notes

- For `omp-plugin/scripts/code_quality.py`, check alias scope, definition order, conditional (“may”) event merging, dict-alias tracking, and star-import bindings when touching the resolver, since a change there affects several rules at once. Extend `_run_self_test` whenever a rule, marker form, or safe-loader entry changes, including a case where an allow marker for one rule must not suppress another.
- For `omp-plugin/scripts/codebase_inventory.py`, check sorted traversal despite the LIFO stack, submodule detection, symlink resolution against the resolved root and ancestors, and the exit-code split between findings and usage errors. Any new finding must be added to `CODES` and covered in `_self_test`.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
