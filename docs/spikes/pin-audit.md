# Pin audit (n1.1, n1.7)

Recorded 2026-12-10. Both clones were `status --short` clean at pin time.

## Submodules

| Path | Remote | Tracked branch | Pinned SHA | Upstream branch HEAD at audit |
|---|---|---|---|---|
| `gsd-core` | `https://github.com/open-gsd/gsd-core.git` | `next` | `bc63f54` (`bc63f5476676e6dcc47cb258aa0ed448715badcc`) | on `next` |
| `plugins` | `https://github.com/cursor/plugins.git` | `main` | `86f7cde` (`86f7cdeff476dad1196e2edc7137488e68b97788`) | on `main` |

`git submodule status` post-commit: ` bc63f54 gsd-core (v1.24.0-112-gbc63f54)`,
` 86f7cde plugins (heads/main)`. No merged upstream trees: `git status`
shows only `.gitmodules` + two gitlinks; no nested working copies.

## CI / gates (landed in `7a9ddc0`)

- `.github/workflows/ci.yml`: ubuntu-latest, zero installs (checkout only);
  checks planning-doc presence, `.gitmodules` entries (gsd-core→next,
  plugins→main), `bash -n` on installer scripts, repo-relative markdown links.
- `.github/workflows/submodule-bump.yml`: weekly schedule + `workflow_dispatch`;
  `actions/checkout@v4` with submodules, `git submodule update --remote`
  per tracked branch, opens bump PR via `gh pr create` on `GITHUB_TOKEN`.
  No third-party actions. Rollback = revert bump commit (pins are SHAs).
- Branch policy from here: no direct pushes; follow-ups via PR + Muse review.

## Quality-bar evidence

- `python3 -c yaml.safe_load` passes on both workflows; `bash -n` clean on
  `omp-plugin/scripts/install.sh`; frontmatter headings present on
  `README.md`, `.planning/ROADMAP.md`, `.planning/STATE.md`.
- Muse Code Review path: `.github/workflows/muse-review.yml` (org reviewer
pinned at REVIEWER_REF) runs review + fix loop on every PR synchronize;
target confidence 5/5 with zero open findings (q4: never overridable).
