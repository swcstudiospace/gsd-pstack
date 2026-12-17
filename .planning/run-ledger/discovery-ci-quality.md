# Discovery ledger — quality / CI / rubric / Code Actions (wave 1)

Scope: foundation workflow, branch protection, the "Code Actions"
resolution, merge-method history, baseline commands. Method:
read-only probes (`grep`, `gh api`, `git log`, `sha256sum`); no
gates/formatters run per assignment. Absent evidence is labelled
`UNKNOWN`, never inferred.

## 1. Foundation workflow (`.github/workflows/ci.yml`)

Workflow `CI` (`ci.yml:1`): triggers `pull_request`, `push` to
`main`, `workflow_dispatch` (`ci.yml:3-7`); top permissions
`contents: read` (`ci.yml:9-10`); concurrency per workflow+ref,
cancel-in-progress (`ci.yml:12-14`). Single job `foundation` on
`ubuntu-latest` (`ci.yml:16-18`). Steps in order (`grep -n 'name:'`):

1. Check out, `submodules: true` (`ci.yml:20-25`) — comment: validator fails closed on uninitialized submodules.
2. Install Python dependencies `pip install -r requirements.txt` (`ci.yml:27-28`).
3. Planning frontmatter presence: ROADMAP.md, STATE.md, README.md exist, non-empty, line 1 starts with `#` (`ci.yml:30-38`).
4. Submodule entries: `.gitmodules` gsd-core path/branch=`next`, plugins path/branch=`main` (`ci.yml:40-48`).
5. Shell syntax `bash -n` on installer scripts (at least one must exist) (`ci.yml:50-60`).
6. Upstream plugin presence: `validate-plugins.sh` (`ci.yml:62-64`).
7. Core tools guard (`ci.yml:66-99`): `py_compile` over the core scripts (long single line, `:71`), then 29 `python3 omp-plugin/scripts/NAME.py --self-test` invocations (suite_route, memory_bridge, ralph_milestone, catalog_lint, tool_registry, runner, verdict_gate, run_record, subagent_runner, workbook_verifier, loop_wrapper, ralph_milestone_tool, adversarial_drills, ai_spec_check, capture_queue, graphify_lite, planning_health, roadmap_crud, uat_test_plan, cursor_sdk_scan, harness_drift, cli_agent_lint, teamkit_gates, advisor_packet, plugin_schema_check, thermo_slots, continual_learning, canvas_packet, ui_capture), then `catalog_lint.py --repo .` (`:99`).
8. Registry validation: `tool_registry.py` (`ci.yml:100-101`).
9. Single-writer scan: `run_record.py scan` (`ci.yml:102-103`).
10. Unit tests: `python3 -m unittest discover -s tests` (`ci.yml:104-109`, with comment that suites must gate merges).
11. Set up Node 22 (`ci.yml:110-115`) — TS twin runs by type-stripping, no build step.
12. TypeScript twin self-test: `node suite_route.ts --self-test` (`ci.yml:116-117`).
13. Quality gate self-test (`ci.yml:118-119`).
14. Quality gate YAML (`ci.yml:120-121`): parses workflows + tracked yaml (`quality_gate.py:6,138-154`).
15. Quality gate secrets (`ci.yml:122-123`): scans tracked text under scoped dirs (`quality_gate.py:11,205`).
16. Quality gate links (`ci.yml:124-125`): every repo-relative markdown link in tracked md files (`quality_gate.py:16,224`).
17. Repo-relative markdown links (shell, `ci.yml:126-156`): only README.md, ROADMAP.md, STATE.md, non-recursive check with absolute links rejected.

Not in foundation: no Greptile step (`grep -i greptile .github/workflows/*.yml` → no lines, zero-hit recorded).
Other workflows (not required checks): `muse-review.yml` (§3),
`submodule-bump.yml` weekly cron `0 6 * * 1`, bump-bot PR flow
(`submodule-bump.yml:3-8,50-67` approx from probe).

## 2. Branch protection — live evidence (readable, not unverifiable)
Probed live during discovery:
`gh api repos/{owner}/{repo}/branches/main/protection` → repo
`swcstudiospace/gsd-pstack`, default branch `main`
(`gh repo view --json nameWithOwner,defaultBranchRef`). Returned:
required status checks contexts = `foundation` and
`Ultrathink Muse Review` (app_id 15368, `strict: false`);
`enforce_admins.enabled = true`; required pull-request reviews
object present with `required_approving_review_count = 0`,
`dismiss_stale_reviews = false`, `require_code_owner_reviews = false`,
`require_last_push_approval = false`.
Repo merge settings (`gh api repos/...`): `allow_squash_merge = true`,
`allow_merge_commit = true`, `allow_rebase_merge = true`,
`delete_branch_on_merge = false`, `squash_merge_commit_title =
COMMIT_OR_PR_TITLE`. So GitHub-side, all three merge methods remain
allowed; branch protection gates on the two checks, not on method.
Cross-check vs in-repo claim `STATE.md:56-63`: required checks and
enforce_admins match live. Nuance: STATE says "PR review requirement
active" (:61) while live `required_approving_review_count` is 0 —
a reviews object exists but demands zero approvals; whether authors
count that as "active" is `UNKNOWN` (wording, not a protection gap
in the checks themselves). History in STATE: decision 18 records a
temporary foundation-alone required check (`STATE.md:163-166`);
closeout records restoration to the original Phase 2 configuration
as final step (`STATE.md:253-254`). Current live state matches the
restored shape. Rerun: `gh api repos/swcstudiospace/gsd-pstack/branches/main/protection --jq '{required_status_checks,enforce_admins,required_pull_request_reviews}'`.

## 3. "Code Actions" resolution and the rubric
Zero-hit search recorded: `grep -r -i 'code actions'` over the repo
excluding `.git`, `gsd-core/`, `plugins/`, `.gsd/` → **no lines**.
No workflow, job, check, or doc in this repo is named "Code Actions".
Resolution: in this repository the de-facto gates are (a) the
`foundation` job (§1) and (b) the Muse review workflow
`.github/workflows/muse-review.yml`, whose job is literally named
`Ultrathink Muse Review` (`muse-review.yml:58` approx job name line;
steps at :83,147,159,210,221,225,235,245,265,289,324). Its header
(`muse-review.yml:8-22`) states the mechanics: reviewer imported
from `swcstudiospace/ultrathink` pinned at `REVIEWER_REF`
(`:79` = `1f7eafd4…`, bumped 2026-12-13, E2BIG cherry-pick, deliberately
excluding upstream driver-score gate), job-level write grants
(contents/checks/pull-requests write), token gate fail-closed
(driver exits 2 before review when no shared or enrolled token,
`:147-157`). Run step: `bun ./.muse-reviewer/src/ship/muse-ci.ts`
(`:351`) — review, fix loop to 5/5, verdict check, GitHub auto-merge
armed on pass (`:322-325` comment). Three-bot hierarchy Muse > Qwen
> OpenRouter (`:81-82`, env `:346-351`).
Rubric (existing, in-repo): STATE decision 7 (`STATE.md:84-85`):
"merge gate is PR + Muse 5/5 + green CI, never overridable";
decision 13 records a v2 deviation (foundation-only, STATE.md:104-105);
decision 21 (`STATE.md:259-263`) restores it for v4: "merge gate =
Muse 5/5 + green `foundation` (decision 7 restored … no waiver);
one PR per phase; autonomous merge on green+5/5". Evidence of the
rubric operating: v4 landing record (`STATE.md:361-363` each slice
"Muse 5/5 (incumbent) + green foundation"), v5 PRs #51-#53
(`STATE.md:393-399`, incl. run 49254880952 and fix-loop scores
1.5/2.5/3/4/5 recorded). The parent-locked "adopt_absolute 5/5"
(5 points: delivered scope, relevant tests, unwaived quality gates,
all-green CI on merge commit, reviewed risk+rollback) is **not
defined in STATE.md** — `grep -i 'adopt|delivered scope'` in STATE
hits only unrelated "adopted" uses (`STATE.md:137,170,345` contexts).
Compatibility statement: adopt-absolute-as-parent-defined is
compatible with decision 21 on its face (5/5 + green foundation are
two of the five; the other three are process conditions not
contradicted by any STATE line found). Whether this repo's rubric
*must* be re-expressed in adopt-absolute terms is a HITL decision,
`UNKNOWN` from sources. No source found requiring an additional
"Code Actions" gate beyond foundation + Muse review.

## 4. Merge-method history (git archaeology)
`git log --merges --oneline` → 11 merge commits total, PRs #8-#19
(`e61e4a5` #8 … `72da633` #19; note #16 is absent from the merge
list — reason `UNKNOWN` from log alone). `git log -15
--pretty='%h parents:%p %s'` shows every recent PR commit has a
single parent and subject suffix `(#NN)` — the squash shape.
`git log --pretty='%s' | grep -cE '\(#[0-9]+\)$'` → 47 squash-like
subjects. First-parent count 59 of 71 total commits at HEAD
`8cfa5c1`. Spot checks via `gh pr view`: PR #62 mergeCommit
`8cfa5c1…` (= HEAD, single-parent squash), PR #20 mergeCommit
`47bac66` (subject "P6 remediation (part 2) … (SPE-47146)").
Transition point: last true merge is PR #19 (`72da633`); PR #20
onward lands as single-parent squash commits per the log shape.
Caveat: parent-count/subject archaeology proves the *resulting*
history shape, not the button clicked; combined with
`allow_*_merge` all true (§2), the operative method since ~#20 is
squash-in-practice, merge-commit before. Whether squash is
policy-mandated anywhere in writing: `UNKNOWN` — no line found in
STATE/workflows stating it (rubric §3 is check-based, not
method-based). Rerun: `git log --merges --oneline | wc -l` (11);
`git log --first-parent --oneline | head`.

## 5. Baseline commands and recorded results
Commands (CI is the source; local reruns were **not** executed in
this discovery per the skip-gates directive — results below are
the recorded historical values, labelled as such):
- Unit tests: `python3 -m unittest discover -s tests` (`ci.yml:104-109`).
  Recorded counts in STATE: v4 final tree "746 unittests OK (1 skipped
  live-UI by design, 4 expected failures = Wave 2 corpus)"
  (`STATE.md:365-366`); v5 PR #52 parent local "766 OK" (`:395`);
  PR #53 pre-loop base `b535b72` "796 tests OK local" (`:399`).
  Earlier anchors: 334 OK at programme closeout audit
  (`.planning/audit/CLOSEOUT-AUDIT.md:21`), 69 OK at phase 8
  (`.planning/phases/08-tests-ts/08-01-SUMMARY.md:12`). Current-tree
  count at HEAD `8cfa5c1`: `UNKNOWN` (not rerun). Structural probe
  only: 58 `tests/test_*.py` files, 1140 `def test_` occurrences
  (`grep -r -c 'def test_' tests/test_*.py`) — not a unittest count
  (subtests/expected-failures/skips make it non-equivalent).
- Catalog lint: `python3 omp-plugin/scripts/catalog_lint.py --repo .`
  (`ci.yml:99`); STATE v4 record "catalog_lint exit 0; trio 22 synced,
  TS parity 24" (`STATE.md:366-367`) — historical, at registry-42 tree.
- Registry validation: `python3 omp-plugin/scripts/tool_registry.py`
  (`ci.yml:100-101`); single-writer scan `run_record.py scan` (`:102-103`).
- Links: `quality_gate.py links` (`ci.yml:124-125`, scope in
  `quality_gate.py:16,224`) plus the shell check over README/ROADMAP/
  STATE only (`ci.yml:126-156`). No recorded pass/fail count for
  links in STATE found — `UNKNOWN`.
- TS twin: `node omp-plugin/scripts/suite_route.ts --self-test`
  (`ci.yml:116-117`, Node 22 setup `:110-115`); STATE phase-8 record
  exit 0 at join (`STATE.md` Tracking section). Python twin self-test
  is inside the 29-script guard (`ci.yml:72`).
- Quality gate yaml/secrets self-tests (`ci.yml:118-123`): commands
  recorded; results `UNKNOWN` locally (CI-only evidence).
Rerun (when gates are in scope): the five commands above from repo
root; expect unittest `Ran N tests` with N at least the 796 anchor
plus muse-programme additions since PR #53 — exact N `UNKNOWN`
until run.

## 6. Rerun commands, zero-hit index, hash drift
```bash
grep -n '^      - name:' .github/workflows/ci.yml
gh api repos/swcstudiospace/gsd-pstack/branches/main/protection --jq '{required_status_checks,enforce_admins}'
gh api repos/swcstudiospace/gsd-pstack --jq '{allow_squash_merge,allow_merge_commit,allow_rebase_merge,delete_branch_on_merge}'
grep -r -i 'code actions' --exclude-dir=.git --exclude-dir=gsd-core --exclude-dir=plugins --exclude-dir=.gsd .   # no lines
grep -n -i greptile .github/workflows/*.yml                                                                          # no lines
git log --merges --oneline | wc -l                                                                                  # 11
git log --pretty='%s' | grep -cE '\(#[0-9]+\)$'                                                                     # 47
sha256sum .github/workflows/ci.yml .github/workflows/muse-review.yml .planning/STATE.md .planning/ROADMAP.md omp-plugin/registry/tools.json omp-plugin/scripts/suite_route.py omp-plugin/scripts/runner.py
```
Zero-hit searches recorded in this ledger: "Code Actions" (§3, no
lines); Greptile in workflows (§1, no lines); "adopt_absolute /
delivered scope" definition in STATE (§3, no hit). Hashes: ci.yml
`be4f8747…`, muse-review.yml `e5ef70ac…`, STATE.md `e4d2b74b…`,
ROADMAP.md `47433f56…`, tools.json `3ea0eabe…`, suite_route.py
`ef1d5416…`, runner.py `a10cf962…` — all equal the parent baseline
prefixes given for the listed files. **No drift vs parent baseline**
for suite_route.py, runner.py, tools.json, STATE.md, ROADMAP.md.
Working tree at discovery start: clean except untracked
`.gsd/ci-ship/` (pre-existing, untouched). UNKNOWNs carried:
current-tree unittest count, links pass/fail record, squash-as-policy
written mandate, PR #16 absence from merge list, whether the rubric
must be re-expressed in adopt-absolute terms (HITL).
