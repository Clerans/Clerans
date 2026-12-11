# Install the Clerans GitHub profile README

This package is intended for the special profile repository named **Clerans/Clerans**.

## Files

- `README.md` — the redesigned, minimal profile page.
- `assets/profile-header.svg` — locally stored profile banner.
- `assets/github-stats.gif` and `assets/contribution-graph.svg` — initial placeholders that are replaced with real account data by the first workflow run.
- `.github/workflows/update-github-stats.yml` — scheduled GitHub Actions workflow.
- `scripts/generate_github_stats.py` — generator for live statistics and charts.

## Install

1. Extract the package into a temporary folder.
2. Copy `README.md`, `assets/`, `.github/`, and `scripts/` into the root of `Clerans/Clerans`.
3. Commit and push the changes to the default branch.
4. In the repository, open **Settings → Actions → General** and ensure the workflow has permission to read and write repository contents. The workflow requests `contents: write`; repository or organization policy must allow it.
5. Open **Actions → Update GitHub profile statistics → Run workflow**.
6. After the workflow finishes successfully, reload your GitHub profile. The placeholder statistics will have been replaced by generated images based on your account.

The workflow uses the automatically provided `GITHUB_TOKEN`. No personal access token or additional secret is needed.

## What is refreshed

- `assets/github-stats.gif` — animated contributions, commits, pull requests, public repositories, and stars earned.
- `assets/contribution-graph.svg` — contribution heatmap for the rolling 12-month period.

The workflow runs daily and when the README, generator, or workflow changes.

## Metric definitions

- **Contributions, commits, and pull requests:** GitHub contribution totals for the rolling 12-month period.
- **Public repositories:** Current public repository count reported by GitHub.
- **Stars earned:** Sum of stars on original public repositories; forks are excluded.
- **Contribution graph:** Daily contribution counts returned by GitHub's contribution calendar.

These values follow GitHub's contribution model. They are not necessarily identical to counting every commit across every branch.

## Troubleshooting

If the workflow fails, inspect the first failed step in the Actions run. Confirm that Actions are enabled and repository settings allow `GITHUB_TOKEN` to write repository contents. Do not put a personal access token in the README or commit one to the repository.
