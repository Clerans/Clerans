# Install the Clerans GitHub profile README

This package is intended for the special profile repository named **Clerans/Clerans**.

## Files

- `README.md` — the redesigned, minimal profile page.
- `assets/profile-header.svg` — locally stored profile banner.
- `assets/github-stats.gif` — an initial placeholder replaced with real account data by the first workflow run.
- `assets/contribution-streak.svg` — locally generated contribution streak card (current streak, longest streak, and last contribution date).
- `.github/workflows/update-github-stats.yml` — scheduled GitHub Actions workflow.
- `scripts/generate_github_stats.py` — generator for live statistics and charts.

## Install

1. Extract the package into a temporary folder.
2. Copy `README.md`, `assets/`, `.github/`, and `scripts/` into the root of `Clerans/Clerans`.
3. Commit and push the changes to the default branch.
4. In the repository, open **Settings → Actions → General** and ensure the workflow has permission to read and write repository contents. The workflow requests `contents: write`; repository or organization policy must allow it.
5. Optionally open **Settings → Secrets and variables → Actions** and add a repository secret named `GH_STATS_TOKEN` containing a GitHub personal access token with minimum read permissions (e.g. `read:user`). If `GH_STATS_TOKEN` is not set, the workflow falls back to the automatic `GITHUB_TOKEN` for public profile and contribution data.
6. Open **Actions → Update GitHub profile statistics → Run workflow**.
7. After the workflow finishes successfully, reload your GitHub profile. The placeholder statistics will have been replaced by generated images based on your account.

## What is refreshed

- `assets/github-stats.gif` — animated contributions, commits, pull requests, public repositories, and stars earned.
- `assets/contribution-streak.svg` — current streak, longest streak across all account history, last contribution date, and active contribution days (`Asia/Colombo` by default, configurable via `STREAK_TIMEZONE`).

The workflow runs daily and when the README, generator, tests, or workflow changes.

## Metric definitions

- **Contributions, commits, and pull requests:** GitHub contribution totals for the rolling 12-month period.
- **Public repositories:** Current public repository count reported by GitHub.
- **Stars earned:** Sum of stars on original public repositories; forks are excluded.
- **Contribution streaks:** Calculated from daily GraphQL contribution calendar counts across all available account history. Days count only when contributions > 0. Current streak starts from today if active, otherwise yesterday; if neither has contributions, it is zero.

These values follow GitHub's contribution model. They are not necessarily identical to counting every commit across every branch.

## Troubleshooting

If the workflow fails, inspect the first failed step in the Actions run. Confirm that Actions are enabled and repository settings allow `GITHUB_TOKEN` to write repository contents. Do not put a personal access token in the README or commit one to the repository.
