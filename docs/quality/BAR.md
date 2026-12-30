# Quality Bar

Enforceable quality bar for every change in this repository. A pull request
merges only when every BLOCKING gate is green. Advisory findings never block
but should be addressed or explicitly deferred.

Sources of truth for CI behavior:

- `.github/workflows/ci.yml` — triggers: `pull_request` (all types),
  `push` on `main`, `workflow_dispatch`. `foundation` job on `ubuntu-latest`,
  checkout with `submodules: true`, concurrency
  `group: ${{ github.workflow }}-${{ github.ref }}` with
  `cancel-in-progress: true`.
- `.github/workflows/muse-review.yml` — triggers: `pull_request` types
  `[opened, synchronize, reopened]` plus `workflow_dispatch` (`pr_number`
  required, `head_ref` optional). Skips fork PRs
  (`head.repo.full_name == github.repository`). Runs on `ubuntu-24.04`,
  `timeout-minutes: 120`, job-scoped `contents: write, checks: write,
  pull-requests: write`, reviewer pinned at `REVIEWER_REF` (40-hex commit,
  never a branch), concurrency `muse-review-<PR#>` with
  `cancel-in-progress: true`.

## 1. Enforceable Checklist

Every PR must satisfy each item. The reviewer checks the box only with
evidence (gate output, test run, or cited code).

- [ ] **Readability** — code follows the repo's existing conventions; names,
      control flow, and comments make intent obvious to a first-time reader.
      No dead code, no commented-out blocks, no unexplained magic values.
- [ ] **Modular boundaries** — changes respect established module/layer
      boundaries (no new cross-layer imports, no second convention for the
      same concern). Shared logic lives in exactly one place.
- [ ] **Explicit error handling** — every failure mode returns or raises an
      explicit, typed error at the boundary where it can be handled. No
      swallowed exceptions, no bare `except`/`catch-all`, no silent `nil` /
      `undefined` propagation.
- [ ] **Input validation with unknown-field rejection** — all external inputs
      (API payloads, configs, frontmatter, workflow inputs) are validated for
      type, range, and shape; unknown fields are rejected, not ignored.
- [ ] **Secure defaults** — the default configuration is the safe one
      (least privilege, deny-by-default, no debug/telemetry exposure). Any
      privilege escalation is explicit and documented.
- [ ] **No secrets in code** — no tokens, passwords, private keys, or
      connection strings in source, tests, fixtures, or history. Secrets come
      from the environment/secret store only.
- [ ] **Deterministic builds** — the same inputs produce the same outputs:
      pinned dependencies/actions (SHA or locked version), no network access
      at build time beyond declared fetches, no unseeded randomness in
      artifacts.
- [ ] **Tests for changed + happy + edge + failure paths** — changed lines are
      covered; each behavior has a happy-path test, boundary/edge-case tests,
      and at least one failure-path test asserting the explicit error above.
- [ ] **Observable operation** — changed behavior is observable: structured
      logging at boundaries, metrics/health signals where a service changes,
      and error output actionable by the operator (what failed, where, what
      to do next).

## 2. Blocking vs Advisory

| # | Signal | Verdict |
|---|--------|---------|
| B1 | Validator exit 0 (planning frontmatter, required docs, submodule entries, installer `bash -n`, upstream plugin presence) | BLOCKING |
| B2 | YAML parse of every changed workflow / config file — `python3 omp-plugin/scripts/quality_gate.py yaml` (PyYAML if importable, else strict minimal check: tab indentation rejected, workflow top-level `name`/`on`/`jobs` required; mode printed); exit 0 ok, 1 violations, 2 usage/io error | BLOCKING |
| B3 | Relative-link check (docs links resolve inside the repo) — `python3 omp-plugin/scripts/quality_gate.py links` (every tracked `*.md` outside `gsd-core/`/`plugins/`; absolute links rejected, anchors stripped, `http`/`mailto:`/fragment-only skipped); exit 0 ok, 1 violations, 2 usage/io error | BLOCKING |
| B4 | CI `foundation` job green (`ci.yml`) | BLOCKING |
| B5 | Muse Code Review **5/5 strict, no override** (per standing user decision — a 4/5 or any open comment blocks merge; only a new green 5/5 run unblocks) — **SKIPPED-BY-HITL for this run** (see deviation note below) | BLOCKING |
| B6 | No secrets committed (scan clean; any hit fails the PR) — `python3 omp-plugin/scripts/quality_gate.py secrets` (tracked text under `.github`, `docs`, `omp-plugin`, `.planning`, `tests`, root `README` — i.e. source, tests, fixtures per §1; violations name `file:line` and pattern only, never the secret value); exit 0 ok, 1 violations, 2 usage/io error | BLOCKING |
| B7 | P4/SPE-47134, P5/SPE-47139, P6/SPE-47143, P7/SPE-47147 and P8/SPE-47151 orchestration contract gates in `foundation` — registry validation `python3 omp-plugin/scripts/tool_registry.py` (28-tool registry; the catalog_lint guard family validates the same registry against the suite docs — there is no parallel registry lint, STATE decision 18), dispatch/enforcement self-test `python3 omp-plugin/scripts/runner.py --self-test`, verdict gating `python3 omp-plugin/scripts/verdict_gate.py --self-test`, single-writer scan `python3 omp-plugin/scripts/run_record.py scan`, P5 primitive self-tests `python3 omp-plugin/scripts/subagent_runner.py --self-test`, `python3 omp-plugin/scripts/workbook_verifier.py --self-test`, `python3 omp-plugin/scripts/loop_wrapper.py --self-test`, P6 flagship self-test `python3 omp-plugin/scripts/ralph_milestone_tool.py --self-test`, and P7/SPE-47147 catalogue conformance suite `tests/test_catalogue_conformance.py` (already run by `python3 -m unittest discover` in `foundation`; named here as blocking — wording only), and P8/SPE-47151 adversarial drills `python3 omp-plugin/scripts/adversarial_drills.py --self-test` (blocking; all scripts under `omp-plugin/scripts/`, also covered by the Core tools guard `py_compile` list); exit 0 required, any non-zero exit fails the job | BLOCKING |
| B8 | `foundation` type check — `mypy` (strict; `core_app`, `omp-plugin/scripts`, `tests`, see `[tool.mypy]`) reports no error | BLOCKING |
| B9 | `foundation` tests with coverage — `coverage run -m unittest discover -s tests`: at least 80% branch coverage overall and every per-module floor listed in `ci.yml` | BLOCKING |
| B10 | `foundation` format check — `ruff format --check .` (line length in `[tool.ruff]`); bulk reformat commits are listed in `.git-blame-ignore-revs` | BLOCKING |
| A1 | Style nits (formatting, import order, comment polish) | ADVISORY |
| A2 | Coverage deltas above the floors (informational; a drop should be justified) | ADVISORY |

> **Deviation note (milestone v2, this run only) — B5 SKIPPED-BY-HITL:** For v2 PRs, Greptile and Muse review are skipped per explicit user HITL (precedent PRs #4-#7, `docs/suite/SYNTHESIS.md`). The extended foundation job (`ci.yml`, including `quality_gate.py` `yaml`/`secrets`/`links`/`--self-test`) is the merge gate for this run. B5 is marked **SKIPPED-BY-HITL** for this run — never claim 5/5.

Blocking semantics: any BLOCKING row red → PR does not merge, no exceptions.
Advisory semantics: may merge with open advisory findings, but each must be
resolved or recorded as deferred with a reason before merge.

## 3. State Definitions

- **PASSING** — every BLOCKING gate in §2 is green on the latest head SHA
  (CI `foundation` green, Muse Review 5/5 with zero open comments, scans
  clean). Advisory findings may be open if recorded. The PR is eligible to
  merge once approvals (below) are met.
- **FAILING** — one or more BLOCKING gates is red on the latest head SHA, or
  a new push superseded the last green run. The PR stays open; the author
  fixes the root cause and pushes a new head, which re-runs all gates.
  Merging is prohibited.
- **DEGRADED** — a gate cannot produce a verdict because the tooling or CI
  itself is down (runner outage, reviewer infra error, scan service
  unreachable — not an author failure). The PR **stays open**; the outage
  reason is recorded on the PR, a retry is scheduled, and re-runs continue
  until a real PASSING/FAILING verdict lands. **Never silently merge** a
  DEGRADED PR as if it were PASSING.

## 4. Merge Gate Matrix

All cells must hold simultaneously. Any single ✗ blocks the merge.

| Gate | Required state | Evidence |
|------|---------------|----------|
| Branch PR | Change arrives via a pull request against `main`; direct pushes to `main` are not the path for reviewed work (`ci.yml` still validates `push` to `main` as a backstop) | Open PR targeting `main` |
| CI foundation green | `foundation` job green on the latest head SHA (docs presence, submodule entries, shell syntax, plugin presence) | Green `CI / foundation` check on head SHA |
| Muse Review 5/5 | Latest Muse Review run on the head SHA grades **5/5 with zero open comments**; strict, no override per standing user decision | Green reviewer verdict check on head SHA |
| Required approvals | None required: branch protection sets `required_approving_review_count: 0`; the Muse 5/5 verdict is the approval. Human review may still be requested per-PR but never gates the merge | Protection config + PR state |
| Scans clean | No secrets committed; YAML parse and relative-link checks pass on the head SHA | Clean scan/lint check outputs |

Merge rule: `branch PR ∧ all-green CI ∧ 5/5 review ∧ approvals ∧ scans
clean ⇒ merge`. Anything else ⇒ PR stays open.
