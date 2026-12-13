# v4 candidates — plugins lane (GSD-Core-side ranking, plugin side)

Scope source: `plugins/*/README.md` + `plugins/*/plugin.json` (incl.
`.cursor-plugin/plugin.json`), `omp-plugin/registry/tools.json` (28 tools),
`omp-plugin/docs/command-suite.md`, `omp-plugin/scripts/validate-plugins.sh`
+ `omp-plugin/required-plugins.txt`, `omp-plugin/scripts/*.py` (14 scripts).

Verdict rule (plugin level):

- **COVERED** — a named coupling exists: the plugin is an `entry_point` /
  `skills[]` in `omp-plugin/registry/tools.json`, or a `command-suite.md`
  entry lists its skill/playbook under its adapted coupling and routes work
  through it. The coupling is named in the table.
- **PARTIAL** — presence/citation only: listed in
  `omp-plugin/required-plugins.txt` (so `validate-plugins.sh` checks the
  path resolves) and/or cited in a suite coupling list, but no registry
  tool names it as `entry_point` and no executable leg runs it.
- **ABSENT** — no registry reference, no suite reference, not in
  `required-plugins.txt`; `validate-plugins.sh` never checks it.

Candidates below rank the PARTIAL + ABSENT plugins, plus — flagged as such —
uncoupled *surfaces* of COVERED plugins (notably `pstack` skills), since a
plugin-level COVERED verdict must not hide 40+ uncoupled skills.

## Verdicts (every first-party plugin, exactly once)

| Plugin | Verdict | Evidence (named coupling or gap) |
|---|---|---|
| `plugins/pstack/` | **COVERED** | Registry: `statechart-verify` (`refuse-when-absent`, entry `plugins/pstack/skills/statechart/SKILL.md`), `verify-forge` (`covered`, skills `create-verification-skill` + `create-formal-verification-skill`); poteto-mode playbooks named in the `verification.playbooks` of `ralph-exec`, `execute-wave`, `ci-ship`, `ralph-debug`, `lifecycle`, `plan-forge`, `spike-prototype`. Suite: 17 refs incl. `architect`/`arena` (plan-forge, `command-suite.md:270-272`), `interrogate` (ci-ship/review-fix), `swarm` (execute-wave), `reflect`/`recall`/`ketchup` (resume-pickup/learn-close). Presence: 5 paths in `required-plugins.txt`. Gap: only ~15 of 60 skills coupled; 24 `principle-*` leaves, `bro`, `correct`, `how`, `make-bot-ui`, `no-prose`, `ketchup-video`, `poteto-help`, `automate-me`, `benchmark-checklist`, `figure-it-out`, `in-your-own-words`, `maintain-*verification*`, agents `comment-sicko`/`poteto-agent` uncoupled (see E-P5). |
| `plugins/ralph-loop/` | **COVERED** | Suite coupling in `ralph-exec` (`command-suite.md:42-43`: `skills/ralph-loop`, `skills/cancel-ralph`), `ralph-milestone` (:772-774), `ralph-debug` (:87-88). Executable leg is Omp-side (`omp-plugin/scripts/ralph_milestone.py`, registry `ralph-milestone`/`ralph-exec` `covered`), which is why no registry row points at the plugin path itself. Surface gap: `skills/ralph-loop-help` uncoupled. |
| `plugins/create-plugin/` | **COVERED** | Registry: `plugin-forge` (`ww-task`, skill `create-plugin-scaffold`, entry `plugins/create-plugin/skills/create-plugin-scaffold/SKILL.md`) and `plugin-review` (`covered`, entry `.../review-plugin-submission/SKILL.md`). Gap: agent `plugin-architect` uncoupled; `plugin-forge` has no executable leg (`ww_note`: estate-derived, WW task until a playbook exists). |
| `plugins/agent-compatibility/` | **COVERED** | Registry: `compat-pass` (`ww-task`, skill `check-agent-compatibility`, entry `plugins/agent-compatibility/skills/check-agent-compatibility/SKILL.md`; `ww_note`: no playbook yet). Gap: agents `compatibility-scan-review`, `docs-reliability-review`, `startup-review`, `validation-review` uncoupled; verdict rests on a `ww-task` leg with no script. |
| `plugins/cursor-team-kit/` | **PARTIAL** | Presence validated: `plugins/cursor-team-kit` is the 6th line of `required-plugins.txt` ("pre-commit/UI gates (/deslop, control-ui, control-cli, no-comments); Omp degrades to main-agent verification at join without them"). Suite-cited (no dedicated registry tool): `loop-on-ci` + `fix-ci` (ci-ship :135-136), `fix-ci` (review-fix :181), `verify-this` (verify-uat :401), `control-ui` (ui-contract :560, ui-review-loop :840). Borrowed as `skills[]` by GSD tools: `fix-ci` in `ci-ship`, `get-pr-comments` in `review-fix`. Gap: `deslop`, `control-cli`, `control-ui` (as executable), `check-compiler-errors`, `fix-merge-conflicts`, `loop-on-ci`, `make-pr-easy-to-review`, `new-branch-and-pr`, `review-and-ship`, `run-smoke-tests`, `weekly-review`, `what-did-i-get-done`, `workflow-from-chats`, agent `ci-watcher` have no registry row or script (see E-P4). **Cursor priority: yes** — Cursor-native gates other repos do not carry. |
| `plugins/thermos/` | **PARTIAL** | Suite-cited only: `thermo-nuclear-review` (secure-gate :484), `thermo-nuclear-code-quality-review` (code-review-deep :889). No registry row, not in `required-plugins.txt`, no script. Agents `thermo-nuclear-review-subagent`, `thermo-nuclear-code-quality-review-subagent` uncoupled (see E-P7). |
| `plugins/continual-learning/` | **PARTIAL** | Suite-cited only: `skills/continual-learning` in `learn-close` (`command-suite.md:682`), with the adaptation table entry at :689 (`disable-model-invocation` → orchestrator dispatch). Registry `learn-close` is `ww-task` with a docs entry_point and no script naming the plugin; agent `agents-memory-updater` uncoupled. Adjacent executable exists: `omp-plugin/scripts/memory_bridge.py` merges recall/reflect capsules but never runs the continual-learning pass (see E-P8). |
| `plugins/advisor/` | **ABSENT** | No registry ref, no suite ref, not required. Surfaces: `skills/advisor`, agent `advisor-subagent` (see E-P6). |
| `plugins/cli-for-agent/` | **ABSENT** | No registry ref, no suite ref, not required. Single surface: `skills/cli-for-agents` (see E-P3). |
| `plugins/cursor-sdk/` | **ABSENT** | No registry ref, no suite ref, not required. Single surface: `skills/cursor-sdk` covering `@cursor/sdk` `Agent.prompt` / `Agent.create`+`send` / `Agent.resume`, auth, streaming, MCP, traps (see E-P1). **Cursor priority: highest** — Cursor-specific crossover value no other repo in this set carries. |
| `plugins/docs-canvas/` | **ABSENT** | No registry ref, no suite ref, not required. Single surface: `skills/docs-canvas` (see E-P9). |
| `plugins/dyl-stack/` | **ABSENT** | No registry ref, no suite ref, not required. Surfaces: `skills/build-figma`, `dyl-mode`, `dyl-ready-pr`, `dyl-review`, `principle-the-algorithm`, agent `dyl-agent` (deferred tail below E-P11; no host leg in Omp for Figma/dyl-mode today). |
| `plugins/grok-voice/` | **ABSENT** | No registry ref, no suite ref, not required. Surfaces: `skills/add-voice`, `add-dictation`, `add-read-aloud`, `debug-voice` (deferred tail below E-P11; Omp has no voice host surface, so the honest class is `refuse-when-absent`). |
| `plugins/harness/` | **ABSENT** | No registry ref, no suite ref, not required. Content: `plugins/harness/pstack/claude-code/` — a Claude-Code-harness mirror of the pstack surface (its own `plugin.json`, `agents/comment-sicko` + `poteto-agent`, and a parallel skills tree mirroring `plugins/pstack/skills/*`). Nothing checks mirror-vs-source drift (see E-P2). |
| `plugins/orchestrate/` | **ABSENT** | No registry ref, no suite ref, not required. Surfaces: `skills/orchestrate` plus `skills/orchestrate/scripts/adapters/README.md` adapter contract (see E-P10). |
| `plugins/origin-apps/` | **ABSENT** | No registry ref, no suite ref, not required. Surfaces: `skills/origin-api`, `skills/port-github-app-to-origin`; carries three plugin manifests (`plugin.json`, `.cursor-plugin/plugin.json`, `.claude-plugin/plugin.json`) — the only plugin exercising multi-harness manifests, and the natural fixture for a schema check against the existing `plugins/schemas/plugin.schema.json` + `marketplace.schema.json` (see E-P11). |
| `plugins/pr-review-canvas/` | **ABSENT** | No registry ref, no suite ref, not required. Single surface: `skills/pr-review-canvas`. Note duplication: `plugins/cursor-team-kit/skills/pr-review-canvas` carries a same-named skill (see E-P9). |
| `plugins/teaching/` | **ABSENT** | No registry ref, no suite ref, not required. Surfaces: `skills/create-learning-path`, `skills/run-learning-retrospective` (deferred tail below E-P11; doc-leg only, lowest crossover value in this set). |

Out of scope: `plugins/third_party/**` — vendor copies by third parties, not
first-party surface, so there is no coupling to rank and editing them is
barred by the read-only-submodule constraint.

## Candidates (PARTIAL + ABSENT surfaces, ranked)

Coverage classes reuse the registry vocabulary in
`omp-plugin/registry/tools.json`: `covered`, `ww-task`, `host-conditional`,
`refuse-when-absent`. Every candidate names its data shape first, then the
executable artifact (stdlib-Python under `omp-plugin/scripts/`, or a
workbook/doc leg where no script is honest).

### E-P1 — `cursor-sdk-scan` (`plugins/cursor-sdk/`, ABSENT) — Cursor priority: highest

- **Surfaces:** `plugins/cursor-sdk/skills/cursor-sdk/SKILL.md` (the plugin's
  only skill: `@cursor/sdk` invocation patterns `Agent.prompt`,
  `Agent.create`+`agent.send`, `Agent.resume`; local-vs-cloud runtime; auth;
  streaming; MCP wiring; error handling; CI/scheduled/chat/webhook patterns).
- **Proposed registry tool:** `cursor-sdk-scan`, coverage `covered`.
- **Data shape first:** input `[{path, text}]` sources of a target repo (or
  `--root` scan); output JSON
  `{findings:[{id,severity,file,line,summary}], counts:{by_id}}` where ids
  are the skill's named traps (e.g. `sdk/auth-missing`, `sdk/resume-without-id`,
  `sdk/unhandled-stream-error`, `sdk/cloud-without-workspace`).
- **Artifact:** `omp-plugin/scripts/cursor_sdk_scan.py` (stdlib regex/AST-lite
  scan over `.ts/.js/.mjs` only; no execution of target code), mirroring the
  `catalog_lint.py` finding shape.
- **Verification leg:** registry row's `verification.done_check` = scan of a
  fixture tree under a new test with known traps exits 0 with the expected
  finding ids; `catalog_lint.py` fifth-source parity (registry ↔ suite ↔
  router) must stay green after the row is added.
- **Effort/risk:** M effort, low risk — read-only scan; main risk is
  false positives on non-SDK `Agent` identifiers, mitigated by requiring the
  `@cursor/sdk` import in-file before any finding fires.

### E-P2 — `harness-drift-check` (`plugins/harness/`, ABSENT)

- **Surfaces:** `plugins/harness/pstack/claude-code/skills/*/SKILL.md` mirror
  tree + `agents/comment-sicko.md`, `agents/poteto-agent.md`, vs the source
  tree `plugins/pstack/skills/*` + `plugins/pstack/agents/*`.
- **Proposed registry tool:** `harness-drift` (suite-adjacent, no new
  `/gsd-poteto` syntax; registry-only row), coverage `covered`.
- **Data shape first:** input = two directory roots; output JSON
  `{only_in_source:[...], only_in_mirror:[...], changed:[{path,source_sha256,mirror_sha256}], counts}` over `SKILL.md`/agent files, sha256 (`hashlib`).
- **Artifact:** `omp-plugin/scripts/harness_drift.py`, read-only; companion
  doc leg: one paragraph in `omp-plugin/docs/command-suite.md` Core tools
  table naming the mirror as non-canonical (source of truth stays
  `plugins/pstack/`).
- **Verification leg:** run against the live tree must produce a stable,
  reviewable drift list (or empty); unit fixture with a planted one-line
  drift must report exactly that path in `changed`.
- **Effort/risk:** S effort, low risk — pure inventory diff; risk is noise if
  the mirror is intentionally divergent, which the `changed` list makes
  visible rather than judged.

### E-P3 — `cli-for-agent-lint` (`plugins/cli-for-agent/`, ABSENT)

- **Surfaces:** `plugins/cli-for-agent/skills/cli-for-agents/SKILL.md`
  (non-interactive flags first, layered `--help` with examples, stdin/pipes,
  actionable errors, idempotency, `--dry-run`, predictable structure).
- **Proposed registry tool:** `cli-agent-lint`, coverage `covered`.
- **Data shape first:** input `{argv_help_text, exit_codes}` captured from a
  target CLI (or `--root` + `package.json`/`pyproject` entry points resolved
  by the caller, never executed); output JSON
  `{findings:[{id,severity,summary}], counts}` with ids
  `cli/no-json-flag`, `cli/no-dry-run`, `cli/help-no-examples`,
  `cli/interactive-default`, `cli/no-stdin`.
- **Artifact:** `omp-plugin/scripts/cli_agent_lint.py` — notably, this repo's
  own scripts already claim this contract (`catalog_lint.py` usage block:
  `--json`, exit codes 0/1/2), giving a self-hosting fixture.
- **Verification leg:** self-test over this repo's `omp-plugin/scripts/*.py`
  `--help` output must pass with zero blockers; fixture CLI text missing
  `--json`/`--dry-run` must yield exactly those ids.
- **Effort/risk:** S effort, low risk — text-shape checks only; risk is
  over-claiming semantics (idempotency) from text, so that rule stays a
  warning, never a blocker.

### E-P4 — `teamkit-gate-check` (`plugins/cursor-team-kit/`, PARTIAL) — Cursor priority: high

- **Surfaces:** `skills/deslop`, `skills/control-cli`, `skills/verify-this`,
  `skills/check-compiler-errors`, `skills/loop-on-ci`,
  `skills/new-branch-and-pr`, `skills/review-and-ship`,
  `skills/run-smoke-tests`, `skills/fix-merge-conflicts`,
  `skills/make-pr-easy-to-review`, `skills/weekly-review`,
  `skills/what-did-i-get-done`, `skills/workflow-from-chats`; agent
  `ci-watcher`. (Already-coupled surfaces `fix-ci`/`get-pr-comments`/
  `control-ui` are excluded — they ride `ci-ship`/`review-fix`/`ui-contract`.)
- **Proposed registry tool:** `teamkit-gates`, coverage `host-conditional`
  (`control-ui`-class legs run only where the host provides them; the static
  legs are `covered`).
- **Data shape first:** input `{changed_files:[{path,text}], ci_status}`
  (caller-supplied, `gh` JSON shape); output JSON
  `{findings:[{id,severity,file,summary}], gates:{deslop,compiler,verify_this}}`
  — `verify_this` restates the task's done predicate (its defining move) as a
  required non-empty field.
- **Artifact:** `omp-plugin/scripts/teamkit_gates.py` (static legs:
  comment-debt/deslop markers reusing the `no-comments` principle already
  cited by `ci-ship`; compiler-error marker scan; changed-file inventory).
  `loop-on-ci`/`ci-watcher` stay a doc leg: the existing bounded-poll rule in
  `command-suite.md` Conventions (poll `--json`, sleep, cap rounds) already
  covers the behaviour, so no new watcher is proposed.
- **Verification leg:** fixture diff with planted comment-debt + a synthetic
  `gh` CI-failure payload must produce the named finding ids; suite
  watch-vs-land precedence section unchanged (no new user syntax).
- **Effort/risk:** M effort, medium risk — `deslop` judgement is the fuzziest
  rule in cursor-team-kit; keep it `warn`-severity until a fixture corpus
  proves precision.

### E-P5 — `pstack-recall-packet` (`plugins/pstack/`, COVERED plugin / ABSENT surfaces) — Cursor priority: high

- **Surfaces:** `skills/swarm`, `skills/reflect`, `skills/recall`,
  `skills/ketchup` (suite-cited in `execute-wave`/`resume-pickup`/
  `learn-close` but registry tools `resume-pickup` and `learn-close` are
  `ww-task` with docs entry_points and no script); the 24 `principle-*`
  leaves (only `principle-prove-it-works` +
  `principle-sequence-verifiable-units` are presence-grounded via
  `required-plugins.txt` → `verification-protocol.md`); uncoupled skills
  `bro`, `correct`, `how`, `in-your-own-words`, `ketchup-video`,
  `make-bot-ui`, `no-prose`, `poteto-help`, `automate-me`,
  `benchmark-checklist`, `figure-it-out`, `maintain-verification-skill`,
  `maintain-formal-verification-skill`; agents `comment-sicko`,
  `poteto-agent` (already named in `command-suite.md` Conventions as
  Cursor-only types that must not be invoked).
- **Proposed registry tool:** promote `resume-pickup` + `learn-close`
  legs (no new tool name, no new user syntax), coverage `ww-task` →
  `covered` for the packet leg.
- **Data shape first:** input `{planning_state, roadmap, memory_capsules}`
  (paths under `.planning/`, `.gsd/memory/*.md`); output JSON
  `{capsule:{where_we_are, open_loops, next_action, evidence_refs[]},
  learnings:[{fact,source_ref}]}` — the `memory_bridge.py` merge output
  extended with `recall`'s capsule fields and `reflect`'s learning rows.
- **Artifact:** extend `omp-plugin/scripts/memory_bridge.py` (it already
  declares recall/reflect capsules as inputs in its docstring but produces
  only a merged brief); add a `--capsule` mode emitting the shape above.
  `principle-*` grounding stays a doc leg: a table in
  `omp-plugin/docs/verification-protocol.md` mapping each principle leaf to
  the doc/script that enforces it, with unmapped leaves listed as such.
- **Verification leg:** `memory_bridge.py --self-test`-style fixture (capsule
  files under a temp `.gsd/memory/`) must yield a capsule whose
  `evidence_refs` all resolve to real files; `learn-close` done-check
  ("learnings persisted with source refs") becomes machine-checkable.
- **Effort/risk:** M effort, medium risk — transcript-mining (`reflect`)
  must stay file-input-only (no transcript access in Omp workers), so the
  packet records `source_ref: unverified` rather than inventing learnings.

### E-P6 — `advisor-briefing` (`plugins/advisor/`, ABSENT)

- **Surfaces:** `plugins/advisor/skills/advisor/SKILL.md`, agent
  `agents/advisor-subagent.md` (second-model consultation before major
  decisions, when stuck, and pre-"done").
- **Proposed registry tool:** `advisor-consult`, coverage `host-conditional`
  (runs only where the host can route a stronger model; Omp worker brief
  already assigns effort per task, so the packet is the portable part).
- **Data shape first:** output JSON
  `{briefing:{decision_point, evidence_refs[], open_options[], done_claim},
  verdict:{recommendation, risks[], next_local_step} | null}` — `verdict`
  null is a legal, recorded outcome (consultation unavailable), never a
  fabricated approval.
- **Artifact:** workbook/doc leg in `omp-plugin/docs/command-suite.md`
  (new subsection under Core tools, no new `/gsd-poteto` entry) +
  `omp-plugin/scripts/advisor_packet.py` that assembles `briefing` from
  caller-supplied refs (file paths + the worker's done-claim string).
- **Verification leg:** fixture briefing with a dangling evidence ref must
  fail closed (`verdict: null`, finding `advisor/evidence-missing`); a
  complete fixture packet round-trips through `json.loads` unchanged.
- **Effort/risk:** S effort, low risk — packet assembly only; explicitly
  does not claim any model-routing capability the host lacks.

### E-P7 — `thermo-review-slots` (`plugins/thermos/`, PARTIAL)

- **Surfaces:** `skills/thermo-nuclear-review`,
  `skills/thermo-nuclear-code-quality-review`, `skills/thermos`; agents
  `thermo-nuclear-review-subagent`, `thermo-nuclear-code-quality-review-subagent`.
  (Duplicate surface inside `plugins/cursor-team-kit/`: its
  `thermo-nuclear-code-quality-review` skill + agent — dedupe note in E-P9's
  spirit applies here too: thermos is the canonical copy, team-kit the fork.)
- **Proposed registry tool:** `thermo-review`, coverage `ww-task` (the
  parallel-subagent slot booking is a worker task until Omp slot semantics
  exist; the slot *plan* is the executable part).
- **Data shape first:** input `{branch_ref, scope_paths[]}`; output JSON
  `{slots:[{rubric:"correctness"|"security"|"maintainability",
  surface, assignee_kind, packet_ref}], verdict_tsv_ref}` — TSV verdict
  shape reuses the `show-me-your-work` one-TSV convention already coupled
  in `audit-sweep` (`command-suite.md:445`).
- **Artifact:** workbook/doc leg: extend the `audit-sweep`/`secure-gate`
  entries in `command-suite.md` (where both thermos skills are already
  cited :484/:889) with the slot-plan table; `omp-plugin/scripts/thermo_slots.py`
  emits the slot plan JSON from scope paths (file inventory only).
- **Verification leg:** slot plan for a fixture scope must cover all three
  rubrics exactly once; missing scope path fails closed (empty slots +
  finding), never a bare "reviewed" claim.
- **Effort/risk:** S effort, low risk — planning artifact only; the review
  itself remains a WW task, stated in the registry `ww_note`.

### E-P8 — `continual-learning-bridge` (`plugins/continual-learning/`, PARTIAL)

- **Surfaces:** `plugins/continual-learning/skills/continual-learning/SKILL.md`
  (incrementally keep `AGENTS.md` current from transcript changes), agent
  `agents/agents-memory-updater.md`.
- **Proposed registry tool:** leg of existing `learn-close` (`ww-task` →
  `covered` for the diff leg), no new tool name.
- **Data shape first:** input `{agents_md_text, learning_rows:[{fact,source_ref}]}`
  (the E-P5 learning rows are the natural feeder); output JSON
  `{proposed_edits:[{anchor_line, new_text, source_ref}], skipped:[{fact,reason}], counts}`.
  No edit is applied by the script — `proposed_edits` is a reviewable patch
  plan, preserving the plugin's "propose, orchestrator applies" shape.
- **Artifact:** `omp-plugin/scripts/continual_learning.py`, fed by and
  feeding `memory_bridge.py` (bridge merges capsules → learning rows →
  proposed `AGENTS.md` edits); doc leg: the `learn-close` adaptation table
  row at `command-suite.md:689` gains the script as its equivalent.
- **Verification leg:** fixture `AGENTS.md` + learning rows with one stale
  fact, one duplicate, one unsourced fact → exactly one proposed edit, one
  skip(duplicate), one skip(unsourced); idempotent on re-run (second run
  proposes zero edits).
- **Effort/risk:** S effort, low risk — text-diff only, no transcript reads;
  risk is anchor drift in `AGENTS.md`, mitigated by failing closed
  (`skipped: anchor-missing`) instead of appending blindly.

### E-P9 — `canvas-packet` (`plugins/pr-review-canvas/` + `plugins/docs-canvas/`, ABSENT)

- **Surfaces:** `plugins/pr-review-canvas/skills/pr-review-canvas/SKILL.md`,
  `plugins/docs-canvas/skills/docs-canvas/SKILL.md`; duplicate surface
  `plugins/cursor-team-kit/skills/pr-review-canvas/SKILL.md` (same name,
  different plugin — the packet check must report the duplication, not pick
  a winner silently).
- **Proposed registry tool:** `canvas-packet`, coverage `host-conditional`
  (Cursor Canvas rendering does not exist in Omp; the packet is the portable
  contract, rendering stays host-side) — degrade to `refuse-when-absent`
  for any leg that requires live canvas state.
- **Data shape first:** input `{kind:"pr-review"|"docs", files:[{path,summary}],
  comments:[{file,line,severity,body}], verdict}`; output = the same object
  validated + normalised (sorted, refs resolved), JSON only.
- **Artifact:** `omp-plugin/scripts/canvas_packet.py` (validator/normaliser);
  doc leg: one row in the Core tools table stating canvas plugins are
  packet-covered, render-host-conditional.
- **Verification leg:** fixture packet with a comment ref to a non-existent
  file must fail with `canvas/dangling-ref`; the two same-named skills'
  packet schemas diffed against each other must produce the duplication
  finding (`canvas/duplicate-surface`).
- **Effort/risk:** S effort, low risk — schema validation only; risk is
  inventing a canvas schema Cursor doesn't use, mitigated by deriving fields
  strictly from the two SKILL.md bodies.

### E-P10 — `orchestrate-adapter-check` (`plugins/orchestrate/`, ABSENT)

- **Surfaces:** `plugins/orchestrate/skills/orchestrate/SKILL.md`,
  `plugins/orchestrate/skills/orchestrate/scripts/adapters/README.md`
  (adapter contract), adapter scripts under that tree.
- **Proposed registry tool:** `orchestrate-adapters`, coverage
  `host-conditional` (adapter *execution* needs the dispatch host; adapter
  *conformance* is static and `covered`).
- **Data shape first:** input = adapter directory; output JSON
  `{adapters:[{name, entry_ref, conforms, findings:[{id,summary}]}],
  counts}` checking the README's stated contract (stdin/stdout shape,
  exit codes, no interactive prompts).
- **Artifact:** `omp-plugin/scripts/orchestrate_check.py` — static text
  conformance over the adapter tree (same finding shape as `catalog_lint.py`).
- **Verification leg:** run over the live `plugins/orchestrate/` tree must
  report each present adapter exactly once; fixture adapter missing its
  stdin handling must yield `orchestrate/no-stdin-contract`.
- **Effort/risk:** S effort, low risk — read-only; neighbouring
  `plugins/dyl-stack/` (`dyl-mode`, `build-figma`, `dyl-agent`) stays
  deferred because its Figma leg has no Omp host surface at all, which is a
  `refuse-when-absent` fact to record, not a check to build yet.

### E-P11 — `plugin-schema-check` (`plugins/origin-apps/`, ABSENT)

- **Surfaces:** `plugins/origin-apps/skills/origin-api`,
  `skills/port-github-app-to-origin`, and its three manifests
  (`plugin.json`, `.cursor-plugin/plugin.json`, `.claude-plugin/plugin.json`) —
  the only multi-harness manifest set in the first-party tree; secondarily
  the uncoupled `create-plugin` agent `plugin-architect` and the
  `compat-pass` agents (`startup-review`, `validation-review`,
  `docs-reliability-review`, `compatibility-scan-review`) as manifest/agent
  fixtures.
- **Proposed registry tool:** leg of existing `plugin-review` (`covered`),
  coverage `covered`.
- **Data shape first:** input `{manifest_paths[]}`; output JSON
  `{results:[{path, schema:"plugin"|"marketplace", valid, errors[]}], counts}`
  validated against the already-present `plugins/schemas/plugin.schema.json`
  and `plugins/schemas/marketplace.schema.json` (keys/name/version shape,
  required fields) — stdlib `json` + a small structural validator, no
  `jsonschema` dependency.
- **Artifact:** `omp-plugin/scripts/plugin_schema_check.py`; extends, does
  not replace, `validate-plugins.sh` (presence stays bash; *shape* becomes
  Python-checkable and reusable by `plugin-forge`'s scaffold output).
- **Verification leg:** all first-party `plugin.json` manifests in the tree
  must validate or be listed with named errors; a fixture manifest missing
  `name` must fail with exactly that field error.
- **Effort/risk:** S effort, low risk — pure structural validation; risk is
  schema drift vs Cursor's live manifest rules, noted as a `ww_note` on the
  registry row rather than silently assumed.

### Deferred tail (named, deliberately not candidates)

- `plugins/dyl-stack/` and `plugins/grok-voice/` (`add-voice`,
  `add-dictation`, `add-read-aloud`, `debug-voice`) and `plugins/teaching/`
  (`create-learning-path`, `run-learning-retrospective`): ABSENT, but every
  surface needs a host capability Omp lacks (Figma, voice I/O) or is a pure
  doc-leg with no executable shape (`teaching`). Record them as
  `refuse-when-absent` facts in a future registry pass instead of building
  packets nobody can consume; revisit only if a host surface appears.
