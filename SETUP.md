# Install the self-hosted GitHub profile statistics

This package is designed for the special profile repository **Clerans/Clerans**.

## Install

1. Replace the repository's `README.md` with this package's `README.md`.
2. Copy `.github/workflows/update-github-stats.yml` into the same path in your repository.
3. Copy `scripts/generate_github_stats.py` into the same path in your repository.
4. Create an `assets` folder if it does not already exist. The workflow creates or updates the generated images in this folder.
5. Commit and push the files to the repository's default branch.
6. Open **Settings → Actions → General** and confirm the workflow has permission to read and write repository contents. The workflow declares `contents: write`; repository or organization policy must not override it.
7. Open **Actions → Update GitHub profile statistics → Run workflow**. Wait for the run to finish successfully, then reload your profile README.

The workflow uses the repository-provided `GITHUB_TOKEN`; no personal access token or additional secret is required. It reads publicly accessible GitHub profile, repository, contribution, and language data. It commits these generated files:

- `assets/github-stats.gif` — animated five-metric strip
- `assets/contribution-streak.svg` — rolling 12-month total, current streak, and longest streak
- `assets/contribution-graph.svg` — local contribution heatmap
- `assets/top-languages.svg` — language distribution from original public repositories

The workflow refreshes the assets daily and when the README, generator script, or workflow changes.

## Metric definitions

- **Contributions:** GitHub contribution-calendar total for the rolling 12-month period.
- **Commits:** GitHub commit-contribution total for the same period.
- **Pull requests:** GitHub pull-request contribution total for the same period.
- **Public repos:** Current public repository count reported by GitHub.
- **Stars earned:** Sum of stars on the account's original public repositories; forks are excluded.
- **Languages:** Aggregated GitHub language-byte totals from original public repositories; forks are excluded.
- **Current / longest streak:** Consecutive contribution days calculated from the returned rolling 12-month contribution calendar.

The contribution totals follow GitHub's contribution model. They are not necessarily the same as counting every commit in every branch. The generator stops with an error rather than publishing incomplete repository totals if GitHub's API does not return the full public repository list.

## If the workflow fails

Open the failed workflow run and inspect its first red step. Confirm that GitHub Actions is enabled and that the repository's Actions permissions allow the workflow to write repository contents. Do not put a personal access token in the README or in the script. The built-in `GITHUB_TOKEN` is supplied securely by GitHub Actions.
