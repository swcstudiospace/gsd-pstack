# Phase 41 — PLAN

## Contract C41

```
# omp-plugin/scripts/runner.py
NEAR_MISS_CUTOFF = 0.8
NEAR_MISS_MAX_SUGGESTIONS = 3
def near_miss(by_name: dict, prompt: str) -> dict | None
    # -> {"token": str, "reason": "separator"|"prefix"|"typo", "suggestions": [str, ...]}
select_tool(registry, prompt, explicit, strict_first_token=False) -> dict
    # adds selection["warnings"] = [str] and selection["near_miss"] = {...} ONLY when
    # explicit is None, no exact first-token hit, and near_miss() is not None.
    # strict_first_token=True raises RunnerError(message) instead (nothing recorded).
dispatch(repo, registry, prompt="", explicit=None, dry_run=False, strict_first_token=False)
CLI: runner.py dispatch ... [--strict-first-token]
     warnings -> stderr as "WARNING: <msg>"; strict -> "ERROR: <msg>" stdout, exit 2
```

near_miss rules (pure, stdlib):
1. Token = first whitespace field, one leading `/` dropped, lowercased, trailing `:;,` stripped repeatedly (same as `_first_token_hit`). Empty prompt, or token already in `by_name` -> None.
2. Name-shaped: `^[a-z0-9]+(?:[-_][a-z0-9]+)+$`, or (raw token began with `/`) `^[a-z0-9][a-z0-9_-]*$`. Anything else (plain words, punctuation, uppercase-only handled by lowercase) -> None.
3. `norm = token.replace("_", "-")`. If `norm != token` and `norm in by_name` -> reason "separator", suggestions [norm].
4. Else if `len(norm) >= 4` and `norm` is a proper prefix of one or more names -> "prefix", suggestions = sorted names (max 3).
5. Else `difflib.get_close_matches(norm, names, n=3, cutoff=0.8)` -> "typo" (suggestions ordered by (-ratio, name)). Else None.

Warning text: `first token '<token>' is not a registered subcommand; did you mean <a>, <b>? Routing continued autonomously (mode <mode>); pass --tool NAME to be explicit, or --strict-first-token to make this an error.`

## Lanes
| Lane | Owned files |
|---|---|
| A runner | `omp-plugin/scripts/runner.py`, `tests/test_runner.py` |
| B guard tests | `tests/test_near_miss.py` (new) |
| docs (orchestrator, inline) | `omp-plugin/docs/workbook-routing.md`, `omp-plugin/docs/command-suite.md`, `CHANGELOG.md`, planning records |

## Verification (phase exit)
- `python3 -m unittest tests.test_runner tests.test_near_miss tests.test_selection_corpus tests.test_selection_log tests.test_fanout_dispatch`
- `python3 omp-plugin/scripts/runner.py --self-test`; `catalog_lint`; quality gates AFTER commit
- Real artifact: `runner.py dispatch --dry-run` on the real registry for `ci-ships`, `ci_ship`, `/refactr`, `ci-sh`, and free text; strict mode; frozen-corpus unchanged.
