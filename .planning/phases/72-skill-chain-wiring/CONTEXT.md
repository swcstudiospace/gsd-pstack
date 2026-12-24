# Phase 72 context: cross-reference wiring into briefs and the work order

- Fan-out worker brief (`fanout_dispatch._render_assignment`): new
  `## Cross-referenced skills` section from `skill_chains.render_tool_refs`
  for the tool's `tools.json` `skills` (Cursor-plugin skill paths +
  descriptions); empty when the tool declares none. The existing
  `## Superpowers discipline` section and the verbatim pstack workbook stay.
- Runner work order (`runner._work_order` + `_work_order_preview`): new
  `superpowers` list from `superpowers_overlay.skills_for(repo overlay,
  tool)`; empty when the overlay is absent or off (`GSD_POTETO_SUPERPOWERS`).
  Dry-run preview and real work order agree (dispatch_score diff check).
- CLI print adds a `superpowers:` line.
