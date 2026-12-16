# Phase 51 — bridge per-subcommand script isolation

Motivation: v10 audit gap 3 — `core_app/bridge.py` loads all seven `omp-plugin/scripts`
modules together, so one missing or broken script returns 503 for every bridge subcommand.
This phase makes loading per script, cached per `(repo_root, script)`, so a failure only
affects the subcommands that need that script and names it in the 503 detail.
