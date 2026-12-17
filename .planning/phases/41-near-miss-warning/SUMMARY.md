# Phase 41 — SUMMARY

Closes the one gap recorded by the v9 audit: the owner decision "silent
fallback / prefix matching follows warn-then-error".

- `runner.near_miss()` (pure, stdlib `difflib`) flags a name-shaped first token
  that is a separator variant (`ci_ship`), a proper prefix of >= 4 chars
  (`ci-sh`) or a close typo, ratio >= 0.8 (`ci-ships`, `/refactr`), of a
  registered subcommand. Plain words and hyphenated English never qualify.
- `select_tool` is wrapped, not rewritten (the prior body is `_select_tool`,
  unchanged): routing, scores, exit codes, run records and the selection log
  are identical; a near miss only adds `selection.warnings` / `near_miss`.
  `runner.py dispatch` prints `WARNING:` on stderr.
- `--strict-first-token` is the "then error" step: usage error (exit 2) before
  anything is recorded, in real and `--dry-run` mode.

Proof: 310 targeted tests (frozen selection corpus included as the
false-positive guard, 100+ prompts), runner self-test 29 checks, real-registry
CLI drive, and three mutants (loosened slug rule, strict no longer raising,
warning leaking into the log) each killed by the new tests.
