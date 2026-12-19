# Phase 72 plan

1. `fanout_dispatch.py`: `skill_refs` param on `_render_assignment`, rendered
   before the Superpowers discipline section; `render_tool_refs(repo,
   by_name[tool])` at the call site.
2. `runner.py`: `_superpowers_skills(repo, tool)`; work order/preview
   `superpowers` field; CLI line.
3. Tests in `tests/test_skill_chains.py` (`BriefWiringTests`,
   `RunnerWiringTests`) covering presence, absence and the env switch.
