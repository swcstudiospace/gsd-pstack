# Phase 42 SUMMARY — Core HTTP bridge

Delivered (contract: PLAN.md + Addendum A):
- `core_app/bridge.py`: seven read-only, bearer-gated subcommands over the real chain
  (`tools`, `route`, `runs`, `run-tree`, `events`, `trace`, `fanout-plan`).
- `core_app/dispatch.py` + `app.py`: per-subcommand `auth` / `wants_config`, typed `SubcommandError`; `help`/`version` byte-identical.
- `core_app/config.py`: `repo_root` / `CORE_REPO_ROOT`.
- `dispatch_events.list_runs` (deleted the duplicated scan in `latest_run_id`).
- `docs/core/HTTP-BRIDGE.md`, CHANGELOG.

Decisions: Tornado is already the locked pinned framework (v5 decision 2), so no adopt/defer
evaluation was needed; the gap was that `/dispatch` could not reach the chain. Additive only (v9 owner
decision: no breaking CLI changes). Run data is gated by the existing fail-closed bearer token.

Evidence (venv with tornado==6.4.1; the two previously erroring files `test_core_app`, `test_checkpoint_http`
were only missing the package and pass: 27 OK baseline):
- 148 targeted tests green (bridge 31 + fanout 8 + existing core/checkpoint/events suites).
- Mutation checks, each killed by a named test and restored byte-identical: auth off (2), events ignoring
  `since` (2), trace honouring caller manifests (1), route calling the wrong function (5), fanout plan call
  broken / unit cap removed / FanoutError swallowed / size cap removed.
- Read-only proof: real repo `.gsd` listing identical before/after the fan-out-plan tests; `verify` command never executed.

Findings fixed in-phase: fan-out test fixture planned against a temp root with no playbook legs (0 bound);
now uses the real root with a `.gsd` before/after snapshot.
Known limit: a script that fails to import disables every bridge subcommand with 503 (all legs load together).
