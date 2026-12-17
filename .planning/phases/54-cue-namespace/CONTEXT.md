# Phase 54 — Governed cue namespace (SPE-48092)

## Why
The v12 audit and the deferred Linear issue SPE-48092 record that tool cues in
`omp-plugin/registry/tools.json` were bare `[pattern, weight]` pairs with no
governed allocation: any tool could add any regex at any weight, and two tools
could claim the same pattern. Selection rationale is logged, but the cue
vocabulary itself was ungoverned.

## Decision
Record a governed `cue_namespace` in the registry root: version, `governed_by`
(`SPE-48092`) and a `families` map. Every cue in `tools.json` is a
`[pattern, weight, family]` triple whose family must come from that namespace
and whose weight must be allowed by the family. Pattern allocations are unique
across tools (one pattern, one owner). `cue_namespace` is required whenever a
registry declares any cue, and every declared family must be allocated to at
least one cue (no dead governance). Validation stays in
`tool_registry.validate_registry` (single checker; `catalog_lint` reuses it).

Runner scoring keeps its scoring formula and `cue:<family>:<pattern>` matched
labels; selection rationale logging (mode, tool, score, cues_matched, rivals,
rationale) is preserved for every outcome: explicit, explicit first token,
autonomous, fallback, ambiguity park and programme-shape park.
