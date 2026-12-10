# Readiness workbook (Omp)

The verification leg for the **plugin-review** tool (`omp-plugin/registry/tools.json`).
It turns the `review-plugin-submission` skill's audit protocol into an
evidence-carrying contract: every checklist item is scored per component
with the evidence that backs the score, so a readiness verdict can be
re-checked item by item instead of trusted as an impression.

## Inputs (all required before section 1)

| Input | Evidence field |
|---|---|
| Plugin under review (name + repo path) | `plugin:` |
| Marketplace context (standalone plugin, or the marketplace repo it registers in) | `marketplace:` |
| Review record location | `record_dir:` — default `.gsd/plugin-review/` in the plugin repo |

## Scoring rules (apply to every item)

- Each item gets a **verdict** — `pass`, `fail`, or `unreviewed` — and an
  **evidence** entry: the file path, command, or output the verdict rests on.
- A missing component is **named, never passed over**: absence scores `fail`
  with the missing path as its evidence.
- A criterion that cannot be checked on this surface scores `unreviewed`,
  never `pass`. Unreviewed criteria are listed in the final report as
  unreviewed — the plugin-review tool's failure behaviour, applied per item.

## Section 1 — Manifest validity

| # | Item | Evidence | Verdict |
|---|---|---|---|
| 1.1 | `.cursor-plugin/plugin.json` exists and parses as valid JSON | path + parse command output | |
| 1.2 | `name` is valid lowercase kebab-case | the name value | |
| 1.3 | Metadata fields coherent: `description`, `version`, `author`, `license` present and consistent | the field values | |
| 1.4 | All declared paths in the manifest exist and are relative | per-path existence check | |

## Section 2 — Component discoverability

| # | Item | Evidence | Verdict |
|---|---|---|---|
| 2.1 | Skills discoverable at `skills/*/SKILL.md` | directory listing | |
| 2.2 | Rules in `rules/` as `.mdc` or markdown variants (or none declared) | directory listing or `none declared` | |
| 2.3 | Agents in `agents/` as markdown files (or none declared) | directory listing or `none declared` | |
| 2.4 | Commands in `commands/` as markdown or text files (or none declared) | directory listing or `none declared` | |
| 2.5 | Hooks config at `hooks/hooks.json` (or none declared) | path or `none declared` | |
| 2.6 | MCP config at `mcp.json` or via `mcpServers` override (or none declared) | path or `none declared` | |

## Section 3 — Component metadata

| # | Item | Evidence | Verdict |
|---|---|---|---|
| 3.1 | Every skill carries `name` and `description` frontmatter | per-skill frontmatter check | |
| 3.2 | Every rule carries valid frontmatter and clear guidance | per-rule frontmatter check | |
| 3.3 | Every agent and command carries `name` and `description` | per-component check | |
| 3.4 | No broken file references from any component | reference scan output | |

## Section 4 — Repository integration

| # | Item | Evidence | Verdict |
|---|---|---|---|
| 4.1 | For a marketplace repo: the plugin has an entry in `.cursor-plugin/marketplace.json` (standalone plugin: record `not applicable`) | marketplace entry or `not applicable` | |
| 4.2 | The entry's `source` resolves to the plugin directory | resolved path | |
| 4.3 | Plugin names in the marketplace are unique | name list | |

## Section 5 — Documentation quality

| # | Item | Evidence | Verdict |
|---|---|---|---|
| 5.1 | `README.md` states the plugin's purpose | README excerpt | |
| 5.2 | `README.md` states installation | README excerpt | |
| 5.3 | `README.md` states component coverage | README excerpt | |
| 5.4 | Optional logo path, if declared, is valid and repository-hosted | path check or `none declared` | |
| 5.5 | Plugin scope is clear and focused (one coherent capability area) | the stated scope | |

## Verdict

- **READY** — every applicable item scores `pass` and no item is
  `unreviewed`. Submission recommended.
- **NOT READY** — any item scores `fail`. The report carries a prioritised
  fix list (blocking items first); the plugin is not submitted.
- **INCOMPLETE** — no `fail`, but at least one item is `unreviewed`. The
  report names the unreviewed criteria; readiness is not claimed either way
  until they are reviewed.

**Reply:** the per-section verdict table with evidence pointers, the overall
verdict (READY / NOT READY / INCOMPLETE), the prioritised fix list on
NOT READY, and the unreviewed list on INCOMPLETE — the skill's required
output (pass/fail report by section, prioritised fix list, final submission
recommendation), with evidence attached.

File the completed workbook record (inputs, the scored table, verdict) under
`.gsd/plugin-review/` in the plugin repo; the plugin-review run's completion
verdict cites this workbook's path as its leg.
