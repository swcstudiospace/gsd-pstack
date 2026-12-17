# Discovery: external structure — Linear, Notion, sync precedent, natural keys, credentials

Wave-1 discovery (A03 ARCH). Repo `/root/src/repos/gsd-pstack` @ `8cfa5c1`.
Read-only pass: **no Linear issues and no Notion pages were created or
edited** (assignment: parent's existing issues only; never create more).

## Live-access status (evidence, not an excuse)

Every live MCP read attempted from this worker session was refused by the
runtime gate with `BLOCKED needs: human-approval`:

| Tool attempted | Result |
|---|---|
| `mcp__linear_list_teams` (query SPE) | BLOCKED needs: human-approval |
| `mcp__linear_get_team SPE` | BLOCKED needs: human-approval |
| `mcp__linear_get_issue SPE-49088`, `SPE-49093` | BLOCKED needs: human-approval |
| `mcp__notion_search` (“ultrathink”, “gsd-pstack”) | BLOCKED needs: human-approval |
| `mcp__ultrathink_sessions` | BLOCKED needs: human-approval |

Consequence stated plainly: **live Linear/Notion contents for the current
programme could not be re-read this pass.** Structure below is therefore
sourced from (a) the assignment/parent brief, (b) in-tree records
(`.planning/STATE.md`, `.planning/ROADMAP.md`, phase CONTEXT files),
(c) the ultrathink-sync skill behaviour, and (d) local ultrathink config
(identifiers only). Anything only-remote is marked unverified-remote and
registered in §6. Corroboration: peer discovery
`.planning/run-ledger/discovery-planning.md:273-279` records the same
absence in-tree (“No `SPE-49093` / `SPE-4910*` string occurs anywhere under
`.planning/`, `omp-plugin/`, or `docs/`… unverifiable-remote”); this pass's
grep for `49088|49093|49101|49107` over `.planning;omp-plugin` found only
that peer line.

## 1. Linear structure

### 1.1 Team / workspace

| Item | Value | Evidence |
|---|---|---|
| Team key | `SPE` | STATE tracking lines name “team SPE” (`.planning/STATE.md:287-288`); every historical issue id below carries the `SPE-` prefix |
| Team display name | Spectrum Web Co | Local ultrathink config `linear.team` = `"Spectrum Web Co"` (`~/.config/ultrathink/config.json`, read this pass; identifier only) |
| Workspace | `swcstudio` | STATE:219 (`https://linear.app/swcstudio/project/gsd-pstack-…`), STATE:288 |
| Historical projects | `P-SPE-17` (gsd-pstack, STATE:218-219,275), `P-SPE-25` (core catalogue expansion, STATE:303) | In-tree |

### 1.2 Current programme (assignment-stated, live-unverified)

| Range | Meaning (per assignment brief) | In-tree evidence | Live evidence |
|---|---|---|---|
| `SPE-49088` | Existing programme parent issue | None in tree (grep zero hits, above) | BLOCKED — `get_issue` refused |
| `SPE-49093..SPE-49100` | Ultrathink graph node issues (8 nodes; `SPE-49093` = n1) | None in tree (peer §10 + this grep) | BLOCKED |
| `SPE-49101..SPE-49107` | Step sub-issues under node `SPE-49093` (n1) — 7 steps | None in tree | BLOCKED |
| Parent-created issues | The ranges above are the parent's own created rows; this pass created none | Assignment instruction | — |

No titles, statuses, labels, parents, or assignees are asserted for
`SPE-49088`, `SPE-49093..49100`, or `SPE-49101..49107` anywhere in this
file: none could be read live, and none exists in-tree. Inventing them
would violate the assignment (“no invented ids” — ranges above are
brief-stated, not invented).

### 1.3 Historical Linear programmes (in-tree record, for pattern)

| Programme | Parent | Subs / graph | STATE evidence |
|---|---|---|---|
| v1–v3 (SPE-47118 programme) | `SPE-47118` | Graph rows `SPE-46719..25` in project `P-SPE-17` (decision 4) | STATE:75-77,252 |
| v2 Core Quality | `SPE-47096` | `SPE-47097..47100` (`[v2-p6]`…`[v2-p9]`) | STATE:220-224 |
| v4 (20 enhancements) | Ultrathink graph `SPE-47941..47947` (n1..n7) | +49 sub-issues; no new Linear projects/issues created | STATE:262-266,287-288 |
| v5 Core | `SPE-48437` | `SPE-48438..48442` | STATE:427-429 |
| v6 Subcommands | `SPE-48751` | `SPE-48752..48755`; ultrathink graph `ut-babdc3b0e7-fc90c42f` rows synced per PR | STATE:476-478 |
| Muse provider | `SPE-48909` | `SPE-48910..48913` (48910 Done); graph `ut-4afa82509d-1e639a75` | STATE:501-503 |

Pattern across all six: one parent/graph issue set per milestone, stable
`SPE-<n>` identifiers reused in place, subs for steps/phases, status
mirrored — never duplicate rows per status change (decisions 4 and 21).

## 2. Notion datasources

| Item | Value | Evidence |
|---|---|---|
| Ultrathink collection (tracker data source) | `collection://be3418f0-d2d8-411b-8677-fa8a95ee63be` | Local config `notion.dataSourceUrl` (`~/.config/ultrathink/config.json`, read this pass). The sync skill queries this collection by `Graph ID` + `Level` + `Step` (skill §1–2) |
| Row shape | `Level = "Task"` (node row), `Level = "Sub-Issue"` rows keyed by `Graph ID` + `Step` number | ultrathink-sync skill: “query the data source for the row where `Level = "Task"` and `Graph ID` equals the `graphId`”; Sub-Issue lookup adds `Step` = step number |
| Kickoff creates rows; sync never does | Row creation is `ultrathink-kickoff`'s job; sync only updates PR/status fields | ultrathink-sync skill frontmatter + “Never create a row to do this” |

Programme pages (historical, in-tree):

| Page | URL / id | Evidence |
|---|---|---|
| Milestone page `gsd-pstack — /gsd-poteto milestone` (v2 section added at join; v4 mirror) | `https://app.notion.com/p/432bc1a0c7ae81f6a434fd0e46667870` | STATE:225-227,291-292 |
| v4 graph task | `https://app.notion.com/p/435bc1a0c7ae8135ab3ce811cbd86bf1?pvs=204` | STATE:263-264,289-290; `12-CONTEXT.md` (phases/12) tracking paragraph |
| v5 page | `https://app.notion.com/p/436bc1a0c7ae81e9a4cfc7d424018bb9?pvs=204` | STATE:428-429 |
| v6 page | Named only (“Notion v6 page”), no URL recorded in-tree | STATE:477 |
| Muse programme page | Named only (“Notion Muse page”), no URL recorded in-tree | STATE:503 |

Current-programme Notion rows (for graph `SPE-49093…`): **unverified-remote**
— `notion_search` was BLOCKED (above), and no in-tree record names a
current graph URL or Graph ID. Row existence, `Level`/`Step` mapping, and
PR/status field values cannot be asserted this pass.

## 3. Sync direction precedent

Chronological, in-tree first, skill behaviour second, current lock last.

| When | Direction / rule | Evidence |
|---|---|---|
| Early decisions (pre-v2) | Linear-first: new Linear project `P-SPE-17`, “in-place stable-key updates, zero duplicates”, Notion milestone/task/step rows **mirroring** status (decision 4) | STATE:75-77 |
| Early decisions | **Linear-wins (q3)**: “live Linear/Notion writes are the tracking source of truth; the local-only outbox alternative was rejected (would manufacture sync debt). Idempotency via stable keys.” (decision 8) | STATE:86-88 |
| v4 commissioning, decision 21 (2026-12-13) | **Reversed for identity/status**: “q1/q2 … settled by repository evidence (confirmed `.planning` wins over mirrors; existing rows reused)”; “no new Linear projects/issues are created for v4 — ultrathink-sync owns row updates” | STATE:262-268; `.planning/phases/12-v4-commissioning/12-CONTEXT.md:18-20`; ROADMAP:194 |
| v5, decision 25 (2026-12-14) | `.planning` criteria source (`REQUIREMENTS.md` AC list); tracking rows recorded per milestone in STATE itself; live substrate legs honest-simulated when credentials absent — “NO live leg is claimed” (25d) | STATE:390-391,411-419,427-432 |
| v6, decision 26 (2026-12-14) | Same shape: criteria source `.planning/phases/21-core-v6-subcommands/REQUIREMENTS.md`; “ultrathink graph `ut-babdc3b0e7-fc90c42f` rows synced per PR” (26e context); `livelegs=allow_host` — honest unavailable, never faked pass (26a) | STATE:435-441,476-478 |
| ultrathink-sync behaviour (current skill) | Finds the Notion Task row **by Graph ID only** in the configured `collection://` data source; updates PR/status fields on the Notion row **and** the matching Linear issue; closes Sub-Issue row + Linear sub-issue in the same update; **never creates rows/issues** (kickoff's job); tracker down → one-line report, other tracker still updates, never blocks the turn | ultrathink-sync `SKILL.md` frontmatter, §1–3 (read this pass) |
| Current locked HITL (this run's brief) | `planning_via_notion`: **`.planning` owns identity/status, Notion mirrors, Linear derived** | Assignment context (parent brief, locked HITL list) |

Reading: the historical Linear-wins rule (decision 8) was superseded for
planning identity by decision 21 (`.planning` wins over mirrors), and the
current lock keeps that direction with Notion as mirror and Linear as
derived. Any live write sequenced Linear-first would contradict the
current lock — see BLOCKS-LIVE-WRITES B-3.

Tracker-configuration precedence (skill §1): trackers come from ultrathink
config — `~/.config/ultrathink/config.json`, `~/.claude/ultrathink.json`,
`<project>/.claude/ultrathink.json`, later files winning; `<repo>/bin/ultrathink status`
prints both as `Notion: …` / `Linear team: …`. This pass read only the
first config's tracker fields (identifiers above). A graph's identity
comes from the nudge `graphId=` or the session state file's
`plan.graphId`; on Graph-ID mismatch the state file's tracking refs belong
to the newer graph and must be ignored (skill §1).

## 4. Natural keys used historically

| Key | Form | Used for | Evidence |
|---|---|---|---|
| Linear issue identifier | `SPE-<n>` | Nodes, parents, step subs; reused in place, never duplicated per status change | STATE passim (§1.3 table); decision 4 “stable-key updates” STATE:76 |
| Linear project identifier | `P-SPE-<n>` (`P-SPE-17`, `P-SPE-25`) | Milestone container | STATE:75,218,303 |
| Ultrathink Graph ID | `ut-<hex>-<hex>` (`ut-babdc3b0e7-fc90c42f`, `ut-4afa82509d-1e639a75`) | Cross-tracker join: Notion `Graph ID` property = Linear description footer `ultrathink graph <graphId>` = session `plan.graphId` | STATE:478,503; ultrathink-sync skill §1–2 |
| Notion collection URL | `collection://<uuid>` | Tracker data source identity | `~/.config/ultrathink/config.json` `notion.dataSourceUrl` (this pass) |
| Notion row composite | (`Graph ID`, `Level` ∈ {Task, Sub-Issue}, `Step`) | Finding/updating exactly one row per node/step without creating rows | ultrathink-sync skill §1–2 |
| Notion page id in URL | `app.notion.com/p/<uuid>` | Programme/milestone pages (§2 table) | STATE:227,264,289,428 |
| Local planning identity | `.planning/` phase dirs + STATE/ROADMAP sections | Source of truth for identity/status under decision 21 + current lock | STATE:268; §3 above |

No other natural key (branch name, PR title, repo) is ever used to find
tracker rows: “Find this graph's rows by Graph ID only — never by branch,
PR title or repo” (ultrathink-sync skill §1).

## 5. Credential env NAMES present (names only — no values read or recorded)

Worker-session environment, filtered names (128 env names total):

- Tracker-relevant: `ULTRATHINK_SWARM_ROOT` — **present**.
- **No `LINEAR_*` and no `NOTION_*` env names are present** in this worker
  environment. Linear/Notion access is via host MCP OAuth, not env vars.
- Other credential-shaped names present (not tracker credentials, listed
  for completeness by name only): `ANTHROPIC_API_KEY`, `GH_TOKEN`,
  `GITHUB_TOKEN`, `GREPTILE_API_KEY`, `OPENROUTER_API_KEY`,
  `SUBSTRATE_TOKEN`, `SUPABASE_ACCESS_TOKEN`, `SWARM_ED25519_KEY`,
  `TELEGRAM_BOT_TOKEN`, `TELEGRAM_HERMES_BOT_TOKEN`,
  `TELEGRAM_OPENCLAW_BOT_TOKEN`.
- File presence (not read): `~/.config/ultrathink/mcp-credentials.json`
  exists (mode 600) — the host MCP credential store. Its contents were
  **not** opened this pass.
- Config keys present in `~/.config/ultrathink/config.json` (key paths
  only): `notion.dataSourceUrl`, `linear.team`, `substrate.url`,
  `ship.*`, `hindsight.*`, `ragflow.*`, `teach.*`, `muse.*`, `swarm.autoRun`,
  `think.engine`, `grok.home`, `hitl.knowledgeBase`.

## 6. BLOCKS-LIVE-WRITES register (still unresolved)

| ID | Blocker | Evidence | Smallest unblock (parent/HITL) |
|---|---|---|---|
| B-1 | Live Linear structure unconfirmed: titles/status/parents/labels of `SPE-49088`, `SPE-49093..49100`, `SPE-49101..49107` unread | `get_issue`/`get_team`/`list_teams` all BLOCKED needs:human-approval (§header); zero in-tree hits | Parent (approval holder) re-reads live and records the fields in `.planning/`, or grants MCP read approval to a named session |
| B-2 | Live Notion rows unconfirmed: current graph's Task/Sub-Issue rows, `Graph ID`, `Step` mapping, PR/status values | `notion_search` BLOCKED; no in-tree current-graph record (§2) | Same as B-1 for the Notion side; confirm rows exist in `collection://be3418f0-…` before any sync write |
| B-3 | Sync-direction conflict: historical Linear-wins (decision 8) vs current lock (`.planning` owns, Notion mirrors, Linear derived) | STATE:86-88 vs STATE:268 + current locked HITL (§3) | Writes must follow the current lock; parent confirms no writer still sequences Linear-first |
| B-4 | Current graph's Graph ID (`ut-…`) not found in local ultrathink state searched (`~/.claude/ultrathink`, `~/.config/ultrathink` — grep for `49093` zero hits) | This pass's grep; skill §1 (nudge `graphId=` wins; state-file mismatch invalidates tracking refs) | Parent supplies the current `graphId`/stateFile from the planner nudge; until then rows cannot be located by Graph ID (the only legal lookup) |
| B-5 | No `LINEAR_*`/`NOTION_*` env credentials in worker env; live access depends on host MCP OAuth approval | §5 env-name list; §header refusals | Approval at the parent/HITL layer (not env injection); do not copy credential material into the repo |
| B-6 | Babysit vs ci-ship indistinguishability can flip a watch-only intent into a landing/merge write | `discovery-workbooks.md` F-2: REG:125-126 dual leg, CS:27-33 prose-only precedence, ROUTER has no babysit entry | Any live PR write must state watch-vs-land explicitly before routing; router-only routing is unsafe for merges |
| B-7 | `feature.md` lifecycle-leg misassignment can misreport lifecycle status from build evidence | `discovery-workbooks.md` F-1: REG:228 lifecycle leg = feature playbook vs CS:236-248 mapping | Lifecycle status writes must cite the CS mapping commands, not the feature leg |
| B-8 | Registry denies the resume playbook that exists (`session-pickup.md`) | `discovery-workbooks.md` F-3: REG:379-383 `playbooks: []` + “no resume playbook exists” vs ROUTER:280 | Parent/HITL rules which layer wins before any live resume/pickup write |

Items B-1…B-5 block **live reads and writes** alike from a worker session;
B-6…B-8 block **safe live writes** even where reads succeed. Closed by
this pass: none of the above — each remains open until the parent/HITL
acts. (Historical programmes in §1.3/§2 are in-tree facts and need no
live re-confirmation to be quoted as history.)

## Method / limits

- Reads: `.planning/STATE.md` (decisions 4, 8, 21, 25, 26 + tracking
  sections), `.planning/ROADMAP.md:194`, `.planning/phases/12-v4-commissioning/12-CONTEXT.md`,
  peer `.planning/run-ledger/discovery-planning.md:255-298`, ultrathink-sync
  skill (`skill://ultrathink-sync`), local ultrathink config tracker fields
  and env **names** only.
- Writes: this file only (plus `discovery-workbooks.md`). No Linear
  issue, Notion page/row, or config file was created or modified.
- No gates/formatters run (assignment: skip gates). `gsd-core/` and
  `plugins/` untouched.
