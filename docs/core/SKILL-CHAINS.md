# Skill cross-reference chains

`omp-plugin/registry/skill-chains.json` declares, per subcommand, the skills
a run crosses into and the pstack workbook it calls after them -- a
**skills -> workbook chain**. Skills come from two sources with one
mechanism: the pinned `superpowers` pack (`superpowers:<skill-id>`) and the
Cursor-plugin / GSD-Core skill trees (`cursor:<name|path>`). Adding a skill
to a subcommand is a manifest entry (plus the skill's own registration); no
control-flow edit is needed.

`omp-plugin/scripts/skill_chains.py` is the stdlib-only validator, resolver
and runner (`check`, `resolve`, `run`, `--self-test`). It validates against
the pinned pack, the tools registry and the real files; it never guesses.

## Manifest shape

```json
{
  "schema_version": 1,
  "max_depth": 3,
  "entries": [{
    "id": "ralph-debug",
    "subcommand": "ralph-debug",
    "invocation_point": "post-execute",
    "purpose": "Root-cause debugging with the TDD discipline before the bug-fix workbook runs.",
    "precedence": 10,
    "skills": ["superpowers:systematic-debugging", "superpowers:test-driven-development"],
    "workbook": "plugins/pstack/skills/poteto-mode/playbooks/bug-fix.md",
    "expected_output": ["name", "iron_law"],
    "failure_policy": "fail_run",
    "verification_participating": false,
    "requires": ["goal"],
    "chain": []
  }]
}
```

| Field | Rule |
|---|---|
| `schema_version` | integer `1` |
| `max_depth` | non-negative integer; skill-to-skill chain hop limit |
| `id` | kebab-case, unique, at most 64 chars |
| `subcommand` | a registry tool name in `omp-plugin/registry/tools.json` |
| `invocation_point` | one of `pre-discuss`, `post-plan`, `post-execute`, `phase-audit` |
| `purpose` | non-empty string, at most 200 chars |
| `precedence` | integer `1..100`; higher wins at `(subcommand, invocation_point)`; a tie is an error naming both entries |
| `skills` | 1..8 unique references `superpowers:<id>` or `cursor:<name|path>`; unknown, non-worker (orchestrator) Superpowers skills, ambiguous or escaping Cursor paths are findings |
| `workbook` | `null` or a repo-relative pstack playbook path (`plugins/pstack/**/playbooks/*.md`) that resolves |
| `expected_output` | non-empty list of result fields (`name`, `description`, `path`, `digest`, `iron_law`, `directives`) every skill result must carry |
| `failure_policy` | `gate`, `fail_run` or `degrade` |
| `verification_participating` | boolean; `true` with `degrade` is rejected (a verification-gated skill may never fail silently) |
| `requires` | optional list from `goal`, `phase` |
| `chain` | optional list of entry ids invoked before this entry; static cycle and depth checks (`a -> b -> a`, `max_depth`) |

Unknown keys (top level or entry) are rejected. Every finding names the
offending entry (`entries[3] (id 'ralph-debug'): ...`).

## Resolution

Per `(subcommand, invocation_point)` the highest `precedence` wins; the
others are recorded in `skipped` with `lower precedence than '<id>' at
<point>`. Chosen entries run in invocation-point order; `chain` entries
run before the entry that names them (runtime cycle and depth checks are a
backstop on top of the static checks).

## Run

`run --subcommand T --goal "..." [--phase N] [--point P]`:

1. Resolves each chosen entry's skills: loads the `SKILL.md`, captures
   `name`, `description`, `path`, `digest` (sha256), and for Superpowers
   `iron_law` + `directives` from `superpowers.json`.
2. Asserts `expected_output`: a missing/empty field is a skill failure
   (`<ref> produced no 'iron_law'`).
3. Invokes the declared pstack workbook: loads it, digests it, takes its
   first heading, and builds `workbook_call.params` with `goal`, `phase` and
   the skill results (`id`, `path`, `digest`) so the workbook sees them.
4. Structured JSON goes to stdout; one diagnostic line to stderr.

`failure_policy` behaviour: `fail_run` / `gate` stop the run with the class
exit code; `degrade` (never with `verification_participating`) records the
entry under `degraded`, marks the envelope `partial` and exits 0.
`verification_participating` failures exit with the verification code (5).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | chain ran / resolved; `status` may be `partial` (`degraded` entries) |
| 1 | manifest invalid (`check` findings; `run` refused with `invalid_manifest`) |
| 2 | usage error, or an entry `requires` an input that was not given |
| 3 | skill failure (missing/unreadable skill, or missing `expected_output`) |
| 4 | workbook failure (missing/empty workbook) |
| 5 | verification-participating entry failed (gate) |
| 6 | skill-to-skill cycle or depth exceeded at runtime |

## Wiring

- **Fan-out worker briefs** (`fanout_dispatch.py`): a tool whose
  `tools.json` `skills` list is non-empty gets a `## Cross-referenced skills`
  section listing each resolved Cursor-plugin skill path and description,
  next to the verbatim pstack workbook and the Superpowers discipline
  section (`superpowers_overlay.py`).
- **Runner work order** (`runner.py`): `_work_order["superpowers"]` lists
  the worker Superpowers skills the tool carries from the overlay
  (`attach` + `always`); empty when the overlay is off/absent. The dry-run
  preview carries the same list.

## Add a skill

1. Register the skill: add a row to `superpowers.json` `skills` (audience,
   iron_law, directives) for a Superpowers skill, or a `SKILL.md` under
   `plugins/<plugin>/skills/<name>/` (or `gsd-core/skills/<name>/`) for a
   Cursor-plugin skill.
2. Add an entry to `skill-chains.json` naming `subcommand`, `skills`,
   `workbook`, `expected_output`, `precedence` and `invocation_point`.
3. Run `python3 omp-plugin/scripts/skill_chains.py check` (also in CI) and
   `skill_chains.py run --subcommand <tool> --goal "..."`.

A missing manifest file is not an error for `resolve`/`run` (`status:
no_chains`, exit 0); `check` reports it as missing so CI can require it.

## CLI

```
skill_chains.py check   [--repo R]
skill_chains.py resolve --subcommand T [--point P] [--repo R]
skill_chains.py run     --subcommand T [--goal G] [--phase N] [--point P] [--repo R]
skill_chains.py --self-test
```
