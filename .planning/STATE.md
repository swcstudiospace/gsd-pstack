# STATE — gsd-poteto

- Milestone: v1 gsd-poteto
- Session anchor: gsd-poteto-w1b
- Current phase: Phase 1 (Repo foundation) — in progress

## Decisions log

1. Submodules + bump-bot: gsd-core and plugins stay as git submodules; updates flow
   via automated bump-bot rather than vendored copies.
2. Repo + installer: gsd-pstack owns the repo skeleton and installer entry points;
   core install logic is not duplicated here.
3. Adapter, no fork: omp-plugin adapts behavior through a thin adapter layer;
   no fork of gsd-core or plugins.
4. New Linear project: track this milestone in a new Linear project rather than
   reusing an existing one.
5. Direct initial push: land the initial milestone work with a direct push rather
   than a stacked-PR sequence.
