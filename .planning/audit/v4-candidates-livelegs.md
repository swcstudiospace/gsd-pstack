# v4 candidates — GSD-Core-side live legs, host-probed (this host)

Date: 2026-12-13 · Repo `gsd-pstack` @ `8f98e5b` (v1–v3 complete on `main`, per
assignment brief; `git rev-parse --short HEAD` → `8f98e5b`).
Scope: rank only the not-fully-live legs named in `.planning/audit/PROGRAMME-AUDIT.md`
§4 and STATE decisions 17–19. **Read-only probing only; no gates, tests, or
formatters were run for this file.** Every host claim below cites the exact
command and its observed output.

> Currency note: `PROGRAMME-AUDIT.md` is superseded as audit of record by
> `.planning/audit/CLOSEOUT-AUDIT.md` (STATE decision 20,
> `.planning/STATE.md:200-219`) and predates decision 18's 28-tool registry.
> Its §4 is therefore treated as the *question list*, not current fact — two
> of its lines are stale on this host today (browser surface, verify-forge
> workbook), which is exactly what the probes below settle.

## Host evidence (probed 2026-12-13, this host)

| Probe | Observed result |
|---|---|
| `google-chrome --version` | `Google Chrome 153.0.8010.36` (`/usr/bin/google-chrome`) |
| `command -v google-chrome google-chrome-stable chromium chromium-browser firefox` | chrome present; `chromium=MISSING chromium-browser=MISSING firefox=MISSING` |
| `playwright --version`; `python3 -c "import importlib.util; print(bool(importlib.util.find_spec('playwright')))"` | `Version 1.62.0`; `playwright_py= True` |
| `find /root/.cache/ms-playwright/chromium-1200 … -name chrome` | `/root/.cache/ms-playwright/chromium-1200/chrome-linux64/chrome` exists (layout is `chrome-linux64/`, not `chrome-linux/`) |
| `command -v tlc lean lake elan mise` | all `MISSING` |
| `command -v java`; `java -version` | `/usr/bin/java`, `openjdk version "21.0.13.1"` |
| `ls ~/.elan/bin /opt/tla /usr/share/tlaplus` | `No such file or directory` (all three) |
| `command -v omp muse node npx bun python3` | all present (`omp=/root/.local/bin/omp`, `node=/usr/bin/node`, `bun=/root/.local/share/reflex/bun/bin/bun`) |

Registry postures at `main` (`omp-plugin/registry/tools.json`):

- `ui-contract` — `coverage: host-conditional`, failure: "without a host
  checker the run records the leg as not-run, never as passed",
  `ww_note`: "the checker leg runs only where the host provides it"
  (`tools.json:584-600`).
- `ui-review-loop` — `coverage: host-conditional`, failure: "pillars that
  cannot be evidenced are scored as not-run, not passed",
  `ww_note`: "the visual leg runs only where the host provides rendering"
  (`tools.json:608-630`).
- `statechart-verify` — `coverage: refuse-when-absent`, failure: "refuses
  when the toolchain is absent; never fabricates a verification result"
  (`tools.json:647-667`).
- `verify-forge` — `coverage: covered`, playbook
  `omp-plugin/docs/forge-acceptance-workbook.md` (`tools.json:682-705`).

---

## E-L1 — `ui-contract` browser/checker leg → **CLOSABLE-HERE**

**Current evidence.** STATE decision 17 recorded the blocker as
"ui-contract + ui-review-loop (browser/CDP host surface)… Path resolution is
not a live browser surface" (`.planning/STATE.md:127-130`), repeated in
PROGRAMME-AUDIT §4 ("CDP/browser execution was not exercised"). That was true
when written; it is no longer true of this host: Chrome 153 and Playwright
1.62 with a downloaded Chromium are all present (probe table above), and the
coupled paths resolve on disk — `gsd-core/commands/gsd/ui-phase.md`,
`plugins/cursor-team-kit/skills/control-ui/SKILL.md`, and the checker agent
`gsd-core/agents/gsd-ui-checker.md` all exist (`ls` probe). The suite entry's
adaptation already specifies the honest fallback: "Omp browser tooling on the
real surface where available; otherwise screenshot/observation artifacts
under `.gsd/ui-contract/` and the gap marked `INCONCLUSIVE`"
(`omp-plugin/docs/command-suite.md:566`), and step 3 is a control-ui pass
over the real surface (`command-suite.md:570-578`). What is missing in-repo
is not a browser — it is a capture harness and a citable verification leg:
the registry entry's `verification.artefacts` is `[]` (`tools.json:592-599`).

**Enhancement E-L1 (smallest form; one shared harness with E-L2):**

- *Artifact:* `omp-plugin/scripts/ui_capture.py` — host-only capture driver:
  given a URL or local file, launches the already-installed Playwright
  Chromium, drives the surface, and files screenshot + accessibility-snapshot
  summary + console/network log under `.gsd/<tool>/runs/<id>/`. If Playwright/Chromium is absent it exits 2 and records
  `INCONCLUSIVE` — it never manufactures a pass, matching the registry
  failure line. It is deliberately *not* stdlib-only like the canonical
  `omp-plugin/scripts/*.py` set: it is a host driver, and it must say so in
  its docstring rather than borrow the canonical set's guarantee.
- *Fixture:* `tests/fixtures/ui_surface.html` — one static page exercising
  the states a UI-SPEC claims (default, empty, error; one labelled control),
  so the leg is provable without a real app.
- *Registry leg:* set `verification.artefacts` on `ui-contract` to the
  capture-record path pattern under `.gsd/ui-contract/runs/`, so
  `verdict_gate.entry_workbooks` derivation (STATE decision 18) has a
  citable leg instead of `[]`.
- *Verification leg:* `tests/test_ui_capture.py` — (a) unit: absent-browser
  path returns the `INCONCLUSIVE`/exit-2 record, never a pass; (b) live,
  `skipUnless` Playwright Chromium is importable *and* downloaded: capture
  the fixture page and assert screenshot + snapshot + console log exist and
  are non-empty. The one real run on this host (fixture capture filed under
  `.gsd/ui-contract/runs/`) is the E-L1 done-evidence.
- *Checker leg boundary:* `gsd-ui-checker` is an LLM agent
  (`gsd-core/agents/gsd-ui-checker.md`, tools Read/Bash/Glob/Grep/Skill),
  not a binary. E-L1 does **not** claim to make the checker deterministic;
  it makes its *input* (captures) real. The checker verdict itself stays
  host/agent-conditional, exactly as `ww_note` says.
- *CI can prove:* the unit paths and the fixture's existence; the
  INCONCLUSIVE refusal. *CI cannot prove:* a live capture — `foundation`
  (`.github/workflows/ci.yml`) installs no browser and no Playwright, and
  adding a browser download is network + minutes for a host-only leg.
  Live capture is therefore host-proved here, CI-skipped-by-design
  (`skipUnless`), never silently passed.

## E-L2 — `ui-review-loop` visual leg → **CLOSABLE-HERE (capture); grading stays agent-conditional**

**Current evidence.** Same host surface as E-L1 (Chrome 153, Playwright
1.62 + Chromium, probe table above); the suite entry already mandates the
honest rule — "unobservable surfaces marked `INCONCLUSIVE`, never graded
from code alone" and "a visual audit without visuals is opinion, not
evidence" (`omp-plugin/docs/command-suite.md:848-849`), with captures
filed under `.gsd/ui-review-loop/` (`command-suite.md:853-865`). The gap is
identical to E-L1: no in-repo capture harness, and the registry entry's
`verification.artefacts` is `[]` (`tools.json:618-629`).

**Enhancement E-L2 (reuses E-L1; no second driver):**

- *Artifact:* extend `ui_capture.py` with a `--surface NAME=URL|FILE`
  repeatable mode (one capture bundle per surface/state), plus
  `omp-plugin/docs/ui-review-workbook.md` — the per-pillar evidence record:
  each of the 6 pillars carries either a capture pointer + contract-line
  divergence, or the literal `INCONCLUSIVE` with the reason. Filed under
  `.gsd/ui-review-loop/runs/<id>/`.
- *Registry leg:* `verification.artefacts` on `ui-review-loop` points at
  the workbook record path, replacing `[]`.
- *Verification leg:* `tests/test_ui_capture.py` (shared with E-L1) adds:
  a record builder asserting a pillar grade without a capture pointer is
  rejected/normalised to `INCONCLUSIVE` (unit, CI-provable), and the live
  fixture capture over `tests/fixtures/ui_surface.html` producing one
  bundle per named surface (host-proved). One real fixture review record
  with all-`INCONCLUSIVE`-or-capture pillars is the done-evidence on this
  host.
- *CI can prove:* the no-capture-no-grade rule and record shape.
  *CI cannot prove:* live captures (same reason as E-L1) or the pillar
  grades themselves (1–4 judgment is the reviewing agent's, per
  `command-suite.md:859-863`). E-L2 closes the *visual evidence* leg, not
  the judgment leg — the `host-conditional` coverage posture should
  narrow to name grading only, not be deleted.

## E-L3 — `statechart-verify` TLC/Lean toolchain → **REFUSE-HONESTLY (keep refuse-when-absent)**

**Current evidence.** Unchanged since decision 17: `command -v tlc lean
lake elan mise` → all `MISSING`; `~/.elan/bin`, `/opt/tla`,
`/usr/share/tlaplus` → `No such file or directory`. Java 21 is present
(`openjdk version "21.0.13.1"`), but Java alone is not TLC — no TLA+ jar
exists at any probed location. The bound skill
(`plugins/pstack/skills/statechart/SKILL.md`, read-only submodule) states
the real requirements: "The first TLA+ run installs TLC and Java with mise
and needs network access", and Lean lookup "checks `LEAN_SYSROOT`, then
`lean` and `lake`… Every resolved binary must report `v4.34.1`. Any other
pin or version exits 2." So closable-here would mean installing mise +
network-fetching TLC and a pinned Lean 4.34.1 — an environment change, not
a repo enhancement, and explicitly not the smallest change.
STATE decision 19(c) already settled this: "statechart-verify keeps its
refuse-when-absent posture as its end-state (Phase 3 gate G2): the
checker's own verdict is machine-produced and meaningless without the real
TLC/Lean toolchain" (`.planning/STATE.md:185-189`).

**Verdict:** no E-L3 enhancement. Keep `coverage: refuse-when-absent` and
the refusal text (`tools.json:660-664`). *CI can prove:* nothing about
TLC/Lean (neither toolchain is installed by `foundation`), and must not
pretend otherwise. Revisit only if a host-image decision pins
mise/TLC/Lean v4.34.1 — that is an A11/host decision, not a v4 code lane.

## E-L4 — `swarm` / `gsd-core` runner kinds, live spawn → **HOST-CONDITIONAL-STAYS**

**Current evidence.** By design, not by omission:
`omp-plugin/scripts/subagent_runner.py:57-58` declares
`HOST_ROUTED_KINDS = {"swarm", "gsd-core"}`; `run_subagent` raises
`SubagentRunnerError` for those kinds without an injected executor —
"host-routed spawning lives outside this repo and no default adapter
exists" (`subagent_runner.py:356-360`) — and the CLI refuses the same way
(self-test at `subagent_runner.py:627-629`). Only `kind="task"` has a real
default adapter (`omp_print_executor`, `subagent_runner.py:203+`), and
`omp` *is* present on this host (`/root/.local/bin/omp`). So the `task`
kind is live-capable here today, while `swarm`/`gsd-core` live spawn
exists only inside a host process that injects an executor (the omp task
host that spawned this session is such a host; no repo code performs it).
PROGRAMME-AUDIT §4 said the same: "host-injected; no live spawn
demonstrated in CI. `subagent_runner` unit/self-tests pass (PR #12), but a
live host spawn is not evidenced here."

**Verdict:** HOST-CONDITIONAL-STAYS. Adding a default swarm/gsd-core
adapter inside this repo would contradict the host-routed design and
duplicate the host's own spawn machinery (deletion-before-addition and
one-convention rules). The honest v4-scoped option, if A01 wants live
evidence rather than a standing caveat, is a *proof record, not code*:
one host-side drill (injected executor → `run_subagent("swarm", …)`
against a trivial prompt) with its Common Result filed under
`.gsd/subagent-runner/runs/<id>/`. *CI cannot prove* live spawn:
`foundation` runs only the fake-executor self-tests
(`.github/workflows/ci.yml:74` step `subagent_runner.py --self-test`),
and no CI runner holds an omp host or swarm credentials. Any claim of a
CI-proved live spawn would be fabricated.

## E-L5 — `verify-forge` workbook (covered in v3) → **recheck: HOST/TARGET-CONDITIONAL-STAYS; workbook leg closed**

**Current evidence (rechecked, not assumed).** PROGRAMME-AUDIT §4 listed
"no named first workbook (truncated in source)" — superseded by decision
19(a): verify-forge graduated to an authored workbook,
`omp-plugin/docs/forge-acceptance-workbook.md` (`.planning/STATE.md:176-182`),
and the registry now declares `coverage: covered` with that playbook as
its citable leg (`tools.json:682-705`, `ww_note` naming the P7 remediation
SPE-47149). The leg is pinned in tests:
`tests/test_catalogue_conformance.py:318-357` asserts verify-forge's sole
leg is exactly that workbook via `verdict_gate.entry_workbooks`, and
`tests/test_workbook_verifier.py:138-144` resolves every entry's workbooks
through `workbook_verifier.discover_workbooks`. The workbook itself is
complete (Inputs table requiring target + known-good build + skill path;
steps 1–7; PASS/FAIL/PARKED verdicts).

**Remaining gap, precisely:** the workbook's *acceptance run* (generated
skill must pass on a known-good build — workbook step 4–5) is
target-conditional by construction: "No target named → stop. verify-forge
parks" (workbook Inputs; registry failure line `tools.json:690`). No
target project is named anywhere in this repo, so there is nothing live
to close in v4 without inventing a target.

**Verdict:** HOST-CONDITIONAL-STAYS (more exactly target-conditional).
No E-L5 code enhancement is proposed. If a future lane wants the drill
without a real target, the closable form would be a fixture target app +
a fixture generated skill under `tests/fixtures/verify-forge/` driven
through workbook steps 1–7 by `tests/test_workbook_verifier.py` — but
that proves the *workbook mechanics*, not acceptance against a real
target, and should be labelled as such. *CI can prove:* workbook
discovery/resolution/conformance (already does, via `foundation`'s
unittest discover). *CI cannot prove:* a step 4–5 acceptance run against
an unnamed target — by the workbook's own rule, that verdict is PARKED.

---

## Quality-hardening candidate — BAR gate not enforced in CI

**Primary candidate E-Q1: B6 secret scan silently excludes `tests/`.**
`docs/quality/BAR.md` §1 requires "No secrets in code — no tokens,
passwords, private keys, or connection strings in source, **tests,
fixtures**, or history." But the enforcing scanner's scope is
`SECRET_SCOPE_DIRS = {".github", "docs", "omp-plugin", ".planning"}`
(`omp-plugin/scripts/quality_gate.py:36`), applied by `_in_secret_scope`
(`quality_gate.py:86-90`); `tests/` is not in scope, so a secret committed
under `tests/` passes the `foundation` "Quality gate secrets" step
(`.github/workflows/ci.yml:103-104`) undetected. BAR's own B6 row repeats
the narrower scope (`docs/quality/BAR.md:68` in the §2 table), so the doc
and the code agree with each other and disagree with §1. Probe evidence
that closing it is safe today: a pattern search over `tests/` for
`gh[pousr]_[A-Za-z0-9]{20,}`, `AKIA[0-9A-Z]{16}`, private-key headers, and
`password\s*=` returned **empty** — no current fixture would trip.

- *Enhancement E-Q1:* add `"tests"` to `SECRET_SCOPE_DIRS` in
  `quality_gate.py:36`; extend the existing `secrets` self-test drill
  (`quality_gate.py:302-336`, which already seeds violations in a temp
  root and asserts ≥6 caught with values never printed) with a
  `tests/`-scoped seeded file; correct the B6 row scope text in
  `docs/quality/BAR.md` to match §1.
- *Verification:* `python3 omp-plugin/scripts/quality_gate.py --self-test`
  (already a `foundation` step) plus the `secrets` subcommand over the
  repo (already a `foundation` step, `ci.yml:103-104`). Fully CI-provable;
  this is the rare gap where CI *can* prove the fix end-to-end.

**Runner-up (named, not proposed as the candidate):** deterministic-build
pinning. BAR §1 requires pinned dependencies/actions, and
`.github/workflows/muse-review.yml` complies (SHA-pinned
`actions/checkout@3d3c42e5…`, `oven-sh/setup-bun@0c5077e5…` at
`muse-review.yml:116-133`), while `foundation` itself uses mutable tags —
`actions/checkout@v4` (`ci.yml:21`), `actions/setup-node@v4`
(`ci.yml:92`), and `submodule-bump.yml:21` likewise `checkout@v4`. SHA-
pinning those three is a trivial, CI-parse-provable hardening, but it is
hygiene, not a coverage hole like E-Q1.

**Checked and *not* gaps:** B1 (validator) is enforced inline in
`foundation` (frontmatter presence, submodule entries, `bash -n`,
`validate-plugins.sh` — `ci.yml:26-66`); B2/B3/B6 are the three
`quality_gate.py` steps (`ci.yml:100-106`); B7's named gates are all
present in the "Core tools guard" + registry + single-writer +
unittest-discover steps (`ci.yml:67-90`), matching `BAR.md` §2 B7.
B5 (Muse Review 5/5) is enforced by the separate `muse-review.yml`
workflow and branch protection (restored per decision 20), not by
`foundation` — by design; BAR's "SKIPPED-BY-HITL for this run" deviation
note (`BAR.md:71-75`) is explicitly scoped to the v2 run and is now stale
text worth a doc touch, not a CI gap. §1 checklist rows (readability,
modular boundaries, explicit error handling, input validation, secure
defaults, tests-for-changed-lines, observable operation) have no
`foundation` step and are enforced only through B5 review + the unittest
discover step; A2 coverage is advisory with no tooling in CI — both are
recorded here as *known* non-enforcement, not silently claimed as gates.

## Summary table

| Leg | Verdict | Enhancement |
|---|---|---|
| `ui-contract` browser/checker | CLOSABLE-HERE | E-L1 shared `ui_capture.py` + fixture + registry artefact leg; live capture host-proved, CI unit-proved |
| `ui-review-loop` visual | CLOSABLE-HERE (capture only) | E-L2 reuses harness + `ui-review-workbook.md`; pillar grading stays agent-conditional |
| `statechart-verify` TLC/Lean | REFUSE-HONESTLY | none — keep `refuse-when-absent` (decision 19c end-state) |
| `swarm`/`gsd-core` runner kinds | HOST-CONDITIONAL-STAYS | none in-repo; optional host-side drill record (no code) |
| `verify-forge` workbook | HOST/TARGET-CONDITIONAL-STAYS | none — workbook leg already closed (decision 19a); live acceptance parks until a target is named |
| BAR B6 secret scope | CLOSABLE-HERE | E-Q1 add `tests/` to `SECRET_SCOPE_DIRS` + self-test seed + BAR B6 text; fully CI-provable |
