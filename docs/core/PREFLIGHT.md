# Preflight gate (`preflight.py`)

Fail-closed, read-only preflight for `/gsd-poteto` runs (v19 phase 79). A run
stops before any mutation (state file, branch, issue, PR) when the workspace is
not ready.

## Checks

| id | passes when |
|----|-------------|
| `roadmap` | `.planning/ROADMAP.md` exists, is non-empty and parses to at least one phase (`### Phase N` heading or `- [x] Phase N` checklist). |
| `state` | `.planning/STATE.md` exists, is non-empty and starts with a heading. |
| `registry` | `omp-plugin/registry/tools.json` loads with a non-empty tools list and `skill_chains.check(root)` reports no findings (strict schema, resolvable skills/workbooks, precedence, cycles). |
| `credentials` | every name passed with `--require-env NAME` is present in the environment with a non-empty value. Names only: values are never printed. |
| `pr_path` | the GitHub CLI resolves (`shutil.which("gh")`, `--gh-bin PATH`, or `--skip-gh` records the check as skipped-ok). |
| `worktree` | with `--require-clean`, `git status --porcelain` is empty; without it the check is ok as "not required". |

## CLI

```
python3 omp-plugin/scripts/preflight.py check [--root R] [--require-env NAME ...]
                                             [--require-clean] [--gh-bin PATH] [--skip-gh]
python3 omp-plugin/scripts/preflight.py --self-test
```

Output is deterministic JSON on stdout:

```
{"ok": bool, "root": "...", "checks": [{"id", "ok", "detail", "remedy"}], "findings": [...]}
```

Exit codes: 0 all checks passed, 1 findings (each names a remedy), 2 usage or
unreadable root.

The gate is read-only: it writes nothing, makes no network call, and its only
subprocess is the read-only `git status` when `--require-clean` is set.

## Tests

`tests/test_preflight.py` (16 tests): valid fixture + real repo pass; roadmap
missing/empty/unparseable; state missing/empty/headingless; dangling skill ref
and malformed/missing manifests; tools registry errors; env names missing,
present and values-not-leaked; invalid env names; `gh` lookup paths;
worktree clean/dirty/unavailable via injected runner; CLI exit codes and
`--self-test`.
