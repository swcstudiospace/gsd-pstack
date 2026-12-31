<!-- openwiki:v1 {"module":"omp-plugin/scripts (3/20)","sourcesHash":"fdb237d0e9c3d2827371170f67fdf1025ff460fcce5a92706b4f3df5baf7553a","sourceSha":"7b08c4dca930646e9932f59bfde146d7004d543e","sources":["omp-plugin/scripts/code_quality.py","omp-plugin/scripts/codebase_inventory.py"]} -->
# omp-plugin/scripts (3/20)

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part provides two standalone command-line utilities for deterministically gating production-code patterns and inventorying a directory tree without opening file contents.

## Interface

- `omp-plugin/scripts/code_quality.py` exposes `main(argv)`, `scan(targets)`, `check_python(path, text)`, `check_web(path, text)`, and the `Violation(path, lineno, rule, message)` tuple. Run as a script it exits via `SystemExit(main())`; with no paths it scans `DEFAULT_TARGETS` (`core_app` and `omp-plugin/scripts` under the repo root derived from `__file__`), with positional paths it scans those, and `--self-test` runs `_run_self_test()`.
- `omp-plugin/scripts/codebase_inventory.py` exposes `inventory(root)`, `main(argv)`, and the closed finding-code tuple `CODES`. Run as a script it requires `--root DIR`, prints one JSON object to stdout, or runs fixture checks with `--self-test`.
- Neither file is imported by the other; each is invoked as a CLI or imported for its functions above.

## Contracts

- `omp-plugin/scripts/code_quality.py` returns exit `0` with no violations, `1` when any violation is printed as `path:lineno: rule: message`, and `2` on missing path or `OSError`/`UnicodeDecodeError` from `scan`. A `SyntaxError` in a scanned Python file becomes a single `parse-error` violation rather than an exception.
- Python rules enforced in `check_python`: `bare-except`, `swallowed-exception` (only `Exception`/`BaseException`, including tuple forms, with `pass`/`continue`/`...`-only bodies), `mutable-default`, `eval-exec`, `shell-true` (literal `shell=True` only), `open-without-encoding` (text mode only; binary mode and non-constant modes are skipped), `path-text-without-encoding`, `assert-in-product`, `unsafe-deserialization`, `unsafe-yaml-load`, and `insecure-tempfile`. Encoding checks accept a non-`None` `encoding=` or the positional equivalent.
- Deserialization, YAML, and tempfile detection resolves roots only through imports, star-import bindings from `_known_star_bindings`, and assignment aliases replayed by `_aliases_at` in scope and definition order; reassignment to a non-canonical value invalidates an alias, and unimported same-spelled roots resolve to `""` and are not flagged. `yaml.load` passes only when its Loader (keyword, positional, or `**` mapping) canonically resolves into `_SAFE_YAML_LOADERS`.
- Allowlist markers suppress only the named rule(s), comma-separated, on the offending line or the line before. Python markers are read from `tokenize` `COMMENT` tokens via `_PY_MARKER_RE`; web markers are read from the comment portion extracted by `_web_comment_text` via `_WEB_MARKER_RE`. Web rules are `dom-html-sink` (assignment, not `==`/`===`) and `js-eval`.
- `omp-plugin/scripts/codebase_inventory.py` emits sorted `files`, `by_ext`, `totals`, `submodules`, `symlinks`, and `findings` with repo-relative POSIX paths; `ext` is the lowercased single suffix or `""`. It prunes directories named `.git`, lists a child directory containing a `.git` file in `submodules` without descending, never descends into symlinked directories, inventories an in-root symlink-to-file under the link path with the target size, and lists an in-root symlink-to-directory in `symlinks`. It exits `0` with no findings, `1` with findings (inventory still printed), and `2` for a missing or non-directory `--root` with error JSON on stderr only.

## Connections

- `omp-plugin/scripts/code_quality.py` depends only on the standard library: `argparse`, `ast`, `io`, `re`, `sys`, `tempfile`, `tokenize`, `pathlib`, and `typing`. Its alias engine (`_collect_alias_scopes`, `_aliases_at`, `_resolve_dotted`, `_map_from`) tracks module/name/dict aliases, conditional (`may`) bindings, star imports, `getattr`, dynamic `__import__`/`import_module`, subscripts, and function-default bindings.
- `omp-plugin/scripts/codebase_inventory.py` depends on `argparse`, `json`, `os`, `subprocess`, `sys`, `tempfile`, `pathlib`, and `typing`; `subprocess` is used only by `_self_test` to exercise CLI exit codes. `inventory` itself uses `os.scandir`, `Path.resolve`, and `stat` sizes only.

## Review notes

- For `omp-plugin/scripts/code_quality.py`, check alias-replay changes against scope chains, class-scope exclusion, definition-order filtering, conditional merges, dict-alias identity, and reassignment invalidation; a change to `_SAFE_YAML_LOADERS`, `_UNSAFE_DESERIALIZERS`, or `_STAR_IMPORT_ALL` changes which calls are flagged, so verify both flagged and duck-typed/reassigned clean cases in `_run_self_test`.
- Verify marker changes preserve rule-specificity and the line/line-before window, and that string literals still cannot forge a marker in either language.
- For `omp-plugin/scripts/codebase_inventory.py`, check symlink handling for the escaping, ancestor-loop, self-referential, and broken cases, that `.git` pruning and submodule non-descent still hold, and that sorting of files, findings, `by_ext`, `submodules`, and `symlinks` stays deterministic. Confirm exit codes `0`/`1`/`2` and that usage errors write nothing to stdout.

<!-- openwiki:generated -->

## Files

- `omp-plugin/scripts/code_quality.py`
- `omp-plugin/scripts/codebase_inventory.py`
