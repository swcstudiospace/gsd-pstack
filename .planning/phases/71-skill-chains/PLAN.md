# Phase 71 plan

1. `omp-plugin/registry/skill-chains.json`: 15 entries across build, debug,
   plan, spike, author, ship, review and spec subcommands (12 Superpowers
   references, 4 Cursor-plugin references).
2. `omp-plugin/scripts/skill_chains.py`: loader, strict validator, resolver
   with precedence/skip recording, runner (skills -> workbook with
   workbook_call params), CLI, self-test.
3. `tests/test_skill_chains.py`: real-manifest tests, validation negative
   paths, resolve/run/CLI exit codes, runtime backstop.
4. CI: `skill_chains.py --self-test` + `skill_chains.py check`; py_compile.
5. Docs: `docs/core/SKILL-CHAINS.md`, README, SKILL.md, SUPERPOWERS.md.
