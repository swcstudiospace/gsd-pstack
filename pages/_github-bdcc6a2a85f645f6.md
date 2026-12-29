<!-- openwiki:v1 {"module":".github","sourcesHash":"43915e8620c47013102e83cba44e7b66517a64e496e90f2f1c206267882657f0","sourceSha":"511d323b3abeca97d9287efc4cb0a0278f7564f5","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase defines the repository's GitHub automation: dependency updates, pull-request and push checks, external review, wiki publishing, and scheduled submodule updates.

## Interface

- `.github/dependabot.yml` configures weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.
- `.github/workflows/bazel.yml` exports the `Bazel` workflow, triggered by `pull_request`, pushes to `main`, and `workflow_dispatch`, with one `bazel` job that builds and tests `//...`.
- `.github/workflows/ci.yml` exports `CI` on the same triggers, with `foundation` (Python 3.12) and `floor-py311` (Python 3.11) jobs.
- `.github/workflows/kernel.yml` exports `Kernel` on `pull_request` and pushes to `main`, with `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate` jobs; `changes` outputs `kernel`.
- `.github/workflows/muse-review.yml` exports `Muse Review` on `pull_request_target` for `opened`, `synchronize`, and `reopened`, plus `workflow_dispatch` requiring `pr_number`, with one `muse-review` job.
- `.github/workflows/openwiki.yml` exports `OpenWiki` on pushes to `main` and `workflow_dispatch` with optional `max_pages` (default `"30"`), with `build` outputting `publishable` and `publish` consuming it.
- `.github/workflows/submodule-bump.yml` exports `Submodule bump` on a weekly Monday 06:00 UTC schedule and `workflow_dispatch`, with one `bump` job.

## Contracts

- Most workflows set top-level `permissions: contents: read`; `.github/workflows/muse-review.yml` adds top-level `checks: read` and `pull-requests: read`, then grants its job `contents: write`, `checks: write`, and `pull-requests: write`. `.github/workflows/openwiki.yml` keeps `build` at `contents: read` and grants only `publish` `contents: write`.
- `.github/workflows/bazel.yml`, `.github/workflows/ci.yml`, and `.github/workflows/kernel.yml` cancel in progress only for `pull_request` runs in their concurrency groups. `.github/workflows/muse-review.yml` always cancels superseded runs for the same PR number. `.github/workflows/openwiki.yml` and `.github/workflows/submodule-bump.yml` set `cancel-in-progress: false`.
- `.github/workflows/bazel.yml` fails when `bazel mod deps --lockfile_mode=update` leaves `MODULE.bazel.lock` dirty, and always uploads that file as an artifact when present.
- `.github/workflows/ci.yml` `foundation` fails on missing, empty, or title-less `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md`; on `.gitmodules` values other than `gsd-core`/`next`, `plugins`/`main`, and `superpowers`/`main`; when neither `omp-plugin/scripts/install.sh` nor `install.sh` exists; and on coverage below the overall setting in `pyproject.toml` or the listed per-module floors. `floor-py311` runs only dependency installation and `python3 -m unittest discover -s tests`.
- `.github/workflows/kernel.yml` treats a non-ancestor base as `kernel=true`; otherwise it diffs `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, and itself. `rust` and `proofs` run only when `kernel` is `true`, `kernel-parity` requires `proofs`, and `kernel-gate` runs with `always()` and accepts only `success` results, or `skipped` when `kernel` is `false`.
- `.github/workflows/muse-review.yml` resolves PR number, ref, SHA, and author before checkout, exits if any remains empty, exits when the PR is cross-repository, and for dispatched runs exits when the supplied SHA or ref differs from the API-reported head. It verifies the reviewer checkout is not a symlink, is at `REVIEWER_REF`, and has a clean status before running the driver.
- `.github/workflows/openwiki.yml` runs `build` only on `refs/heads/main`, sets `publishable=true` only for generator exit codes 0 or 1, and runs `publish` only when that output is `true`. `publish` replaces `index.md` and `pages` from the downloaded artifact and exits without pushing when the staged diff is empty.

## Connections

- Workflows invoke repository paths including `omp-plugin/scripts/*.py`, `omp-plugin/scripts/suite_route.ts`, `omp-plugin/providers/muse-app/muse-app.test.ts`, `core_app`, `tests`, `requirements.txt`, `requirements-ci.txt`, `.github/ci-tools/package.json`, and `.github/ci-tools/package-lock.json`.
- `.github/workflows/kernel.yml` and `.github/workflows/openwiki.yml` fetch external code from `swcstudiospace/ultrathink`; `.github/workflows/muse-review.yml` checks out that repository at `REVIEWER_REF` and runs `.muse-reviewer/src/ship/muse-ci.ts` with working directory `pr-tree`.
- Jobs read repository variables `CI_RUNNER`, `CI_REVIEW_RUNNER`, and `ULTRATHINK_OPENROUTER_MODEL`, and secrets including `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY`, `QWEN_AUTH_JSON`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `SUBSTRATE_URL`, `SUBSTRATE_TOKEN`, and `MUSE_PANEL_SECRET` where referenced.
- Third-party actions are referenced by full commit SHA in the given files, and tool downloads in `.github/workflows/kernel.yml`, `.github/workflows/muse-review.yml`, and `.github/workflows/openwiki.yml` compare downloaded or manifest values against pinned hashes before installation.

## Review notes

- Check trigger, concurrency, and permission changes against each job's actual steps, especially the write grants in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml`.
- Check that any change to paths watched by `.github/workflows/kernel.yml` `changes` also updates the `kernel-gate` expectations, and that skipped jobs remain distinguishable from failed jobs.
- Check coverage floors, Python and Node versions, and submodule expectations in `.github/workflows/ci.yml` against the files and configuration they invoke.
- Check pinned action SHAs, `REVIEWER_REF`, and the duplicated Muse version and hash values in `.github/workflows/muse-review.yml` and `.github/workflows/openwiki.yml` as observable values in both places.
- Check `.github/workflows/submodule-bump.yml` token minting, branch naming, compare-link construction, and the 50,000-character body truncation when its PR-creation step changes.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
