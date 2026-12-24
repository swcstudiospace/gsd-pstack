# Phase 68 plan

1. Pin `superpowers/` as a submodule; CI submodule-entry + `required-plugins.txt`.
2. `omp-plugin/registry/superpowers.json` + `superpowers_overlay.py`
   (`check`/`resolve`/`render`/`flow`, self-test).
3. `fanout_dispatch.py` injects the section between Task and Bar; manifest
   records `superpowers`; warnings surface.
4. Tests: overlay unit tests, fan-out injection tests; mutants killed.
5. `docs/core/SUPERPOWERS.md`, SKILL.md flow paragraph, README.
