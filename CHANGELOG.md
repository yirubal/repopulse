# Changelog

All notable changes to this project are documented here.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-11

First release.

### Added
- `repopulse repo OWNER/NAME`: facts, a health score out of 100 and findings for one repository.
- `repopulse compare A B C...`: many repositories fetched concurrently and ranked, healthiest first.
- `repopulse watchlist add/remove/show` and `repopulse status [--fail-under N]` for a saved list of
  repositories, with exit code 1 when any repository scores below N (for CI).
- Health rules: recent activity, release age, stale pull requests, CI status on the default branch,
  license, and archived repositories.
- Output formats `--format table|json|markdown` and `--out FILE`.
- Disk cache (10 minutes by default), `--no-cache` and `repopulse cache clear`.
- Config file (`config.toml`) with environment variable overrides (`REPOPULSE_*`).
- Automatic retries with exponential backoff for network errors and GitHub 5xx answers.
- Token from `GITHUB_TOKEN` or the GitHub CLI login; anonymous mode with a warning.
