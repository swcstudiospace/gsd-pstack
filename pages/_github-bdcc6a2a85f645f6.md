<!-- openwiki:v1 {"module":".github","sourcesHash":"c02ab4ae57ddd18bb9662c2b5af68948533859544e588e8e1f433a3e26161986","sourceSha":"213a9dad1cdd5b2bc933f87e0832c94495a2c232","sources":[".github/dependabot.yml",".github/workflows/bazel.yml",".github/workflows/ci.yml",".github/workflows/kernel.yml",".github/workflows/muse-review.yml",".github/workflows/openwiki.yml",".github/workflows/submodule-bump.yml"]} -->
# .github

> Written by a model from the files listed below. Whoever can change those files can influence this text: check a claim in the code before relying on it.

This part of the codebase configures GitHub-hosted dependency updates and continuous integration, review, wiki generation, and submodule maintenance.

## Interface

No code exports are defined; GitHub Actions invokes the workflows by event.

- `.github/dependabot.yml` declares `version: 2` and weekly updates for `github-actions` at `/`, `pip` at `/`, `npm` at `/.github/ci-tools`, and `cargo` at `/rust`.
- `.github/workflows/bazel.yml` (`Bazel`) runs on pull requests, pushes to `main`, and manual dispatch, with one `bazel` job.
- `.github/workflows/ci.yml` (`CI`) runs on the same triggers, with `foundation` and `floor-py311` jobs.
- `.github/workflows/kernel.yml` (`Kernel`) runs on pull requests and pushes to `main`, with `changes`, `rust`, `proofs`, `kernel-parity`, and `kernel-gate` jobs.
- `.github/workflows/muse-review.yml` (`Muse Review`) runs on `pull_request_target` for `opened`, `synchronize`, and `reopened`, plus manual dispatch requiring `pr_number`, with one `muse-review` job.
- `.github/workflows/openwiki.yml` (`OpenWiki`) runs on pushes to `main` and manual dispatch with `max_pages` defaulting to `"30"`, with `build` and `publish` jobs.
- `.github/workflows/submodule-bump.yml` (`Submodule bump`) runs weekly at `0 6 * * 1` and on manual dispatch, with one `bump` job.

## Contracts

- Top-level permissions are read-only: `contents: read` in all shown workflows, plus `checks: read` and `pull-requests: read` in `.github/workflows/muse-review.yml`. Writes appear only at job level in `muse-review` (`contents`, `checks`, `pull-requests`), in `publish` in `.github/workflows/openwiki.yml` (`contents`), and via the minted app token in `.github/workflows/submodule-bump.yml`.
- In `.github/workflows/bazel.yml`, the `bazel` job is skipped for fork pull requests, runs `bazel mod deps --lockfile_mode=update`, and exits `1` if `git status --porcelain -- MODULE.bazel.lock` is non-empty; it then runs `bazel build //... --config=ci` and `bazel test //... --config=ci`, and always uploads `MODULE.bazel.lock` with `if-no-files-found: ignore`.
- In `.github/workflows/ci.yml`, `foundation` installs Python dependencies with `--require-hashes`, runs `ruff check`, `ruff format --check`, and `mypy`, exits `1` for missing, empty, or title-less `.planning/ROADMAP.md`, `.planning/STATE.md`, or `README.md`, and exits non-zero unless `.gitmodules` maps `gsd-core` to `next` and `plugins` and `superpowers` to `main`. Unit tests run under coverage with per-module `--fail-under` floors listed in the step (for example `core_app/app.py 80`, `omp-plugin/scripts/pr_merge.py 92`); `floor-py311` repeats test discovery on Python 3.11.
- In `.github/workflows/kernel.yml`, `changes` outputs `kernel=true` when the base SHA is not an ancestor of `HEAD` or when `git diff` over `rattle`, `rust`, `omp-plugin`, `tests`, `requirements.txt`, and itself returns `1`, `kernel=false` on `0`, and exits with any other status. `kernel-gate` always runs and accepts only result/kernel pairs matching `success:*` or `skipped:false`.
- In `.github/workflows/muse-review.yml`, the resolve step exits `1` when PR coordinates remain empty, when `isCrossRepository` is not `"false"`, or when a dispatched `head_sha` or `head_ref` differs from the API values. The reviewer checkout must equal `REVIEWER_REF`, not be a symlink, and have an empty `git status`; the Muse and Qwen install steps exit `1` when downloaded artifacts do not match their pinned SHA-256 or integrity values.
- In `.github/workflows/openwiki.yml`, `build` runs only when `github.ref == 'refs/heads/main'`, exits `1` without `MUSE_AUTH_JSON` or on a failed `muse usage` preflight, and sets `publishable=true` only for generator exit statuses `0` or `1`. `publish` runs only when that output is `"true"` and performs no checkout.
- `.github/workflows/submodule-bump.yml` exits `0` without opening a PR when `git diff --quiet` succeeds after updating `gsd-core` and `plugins`.

## Connections

The workflows depend on pinned `actions/*`, `bazel-contrib/setup-bazel`, `oven-sh/setup-bun`, and `actions/create-github-app-token` revisions; on runner variables `vars.CI_RUNNER` and `vars.CI_REVIEW_RUNNER`; on Python 3.11/3.12, Node 22, Bun 1.4.0, Cargo, and Bazelisk 1.31.0; on repository paths including `requirements.txt`, `requirements-ci.txt`, `tests`, `rust`, `rattle`, `omp-plugin/scripts`, `core_app`, and `.github/ci-tools/package.json` with its lockfile; and on the external repositories `swcstudiospace/ultrathink` and the Muse lookaside download endpoint referenced in the install steps. Named secrets include `MUSE_OAUTH_TOKEN`, `MUSE_AUTH_JSON`, `QWEN_AUTH_JSON`, `MUSE_BOT_APP_ID`, `MUSE_BOT_PRIVATE_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY`, `SUBSTRATE_URL`, `SUBSTRATE_TOKEN`, and `MUSE_PANEL_SECRET`.

## Review notes

Check any change to triggers, `permissions`, job `if` conditions, or concurrency groups, especially the `pull_request_target` entry and job-level write grants in `.github/workflows/muse-review.yml` and the split between `build` and `publish` in `.github/workflows/openwiki.yml`. Verify that pinned action SHAs, `REVIEWER_REF`, `MUSE_VERSION`/`MUSE_SHA256`, `BAZELISK_SHA256`, `QWEN_INTEGRITY`, and `OMP_SHA256` are updated together wherever duplicated. When editing `.github/workflows/kernel.yml`, recheck the diff path list against the `kernel-gate` acceptance pattern; when editing `.github/workflows/ci.yml`, recheck submodule branch expectations and each coverage floor value.

<!-- openwiki:generated -->

## Files

- `.github/dependabot.yml`
- `.github/workflows/bazel.yml`
- `.github/workflows/ci.yml`
- `.github/workflows/kernel.yml`
- `.github/workflows/muse-review.yml`
- `.github/workflows/openwiki.yml`
- `.github/workflows/submodule-bump.yml`
