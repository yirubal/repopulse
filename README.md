# repopulse

[![CI](https://github.com/yirubal/repopulse/actions/workflows/ci.yml/badge.svg)](https://github.com/yirubal/repopulse/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)

**Check the health (the "pulse") of GitHub repositories from your terminal.**

Is a library still maintained? Are pull requests waiting weeks for a review? Is CI on `main` red?
`repopulse` answers in one command, for one repository or many at once.

![repopulse demo](docs/demo.svg)

## Why

- **Choosing a dependency.** Instead of opening five GitHub tabs, compare candidates side by side:
  `repopulse compare encode/httpx psf/requests aio-libs/aiohttp`.
- **Maintaining several repos.** Keep a watchlist and run `repopulse status` on Monday morning to see
  which repos have ignored PRs or failing CI.
- **Reporting and automation.** `repopulse status -f markdown -o report.md` produces a report to paste
  into Slack or an issue. `--fail-under 70` turns it into a CI gate.

## Install

Requires Python 3.12+.

```bash
uv tool install git+https://github.com/yirubal/repopulse   # or: pipx install git+https://github.com/yirubal/repopulse
repopulse --version
```

**Authentication.** repopulse uses `GITHUB_TOKEN` if it is set, otherwise your GitHub CLI login
(`gh auth login`), otherwise anonymous mode (60 requests/hour). The token is never printed, logged or stored.

## Usage

```bash
repopulse repo encode/httpx                       # one repo: facts, score and findings
repopulse compare encode/httpx psf/requests       # several repos, healthiest first

repopulse watchlist add encode/httpx psf/requests # save repos to check regularly
repopulse status                                  # check the whole watchlist
repopulse status --fail-under 70                  # exit code 1 if any repo scores below 70

repopulse status -f markdown -o report.md         # Markdown report
repopulse repo encode/httpx -f json | jq '.repos[0].score'

repopulse --no-cache repo encode/httpx            # skip saved answers for this run
repopulse cache clear                             # delete saved answers
```

Shell completion: `repopulse --install-completion`.

### How the score works

Every repo starts at 100 and loses points for each problem:

| Signal | Penalty |
|---|---|
| No pushes for 180+ days (90+ days) | −30 (−10) |
| CI failing on the default branch | −25 |
| Stale pull requests (no activity for 14+ days, drafts ignored) | −3 each, max −25 |
| No release, or latest release older than a year | −10 / −15 |
| No CI runs found | −5 |
| No license | −5 |
| Archived | score 0 |

The thresholds can be changed in the config file.

### Output formats

`--format/-f table|json|markdown` and `--out/-o FILE` work on `repo`, `compare` and `status`.
JSON has the same shape for one repo or many: `{tool, generated_at, repos: [...], errors: [...]}`,
with repos ordered healthiest first. Results go to stdout and progress or warnings go to stderr,
so piping is always safe. Colours are turned off when the output isn't a terminal or `NO_COLOR` is set.

### Configuration

`~/.config/repopulse/config.toml` on Linux (`repopulse watchlist show` prints the exact path):

```toml
watchlist = ["encode/httpx", "psf/requests"]
stale_pr_days = 14        # a PR untouched this long counts as stale
inactive_days = 180       # no pushes for this long = inactive
release_stale_days = 365  # latest release older than this = stale
cache_ttl_seconds = 600   # 0 turns the cache off
max_concurrency = 8       # repos fetched at the same time
```

Any setting can be overridden for one run: `REPOPULSE_STALE_PR_DAYS=30 repopulse status`.

### Exit codes

`0` ok · `1` a repo scored below `--fail-under` · `2` bad input or config · `3` GitHub or network problem

## Architecture

```mermaid
flowchart LR
    CLI["cli.py<br/>commands, options"] --> SVC["service.py<br/>fetch_snapshot / fetch_many"]
    SVC --> GH["github.py<br/>async client, pagination,<br/>retry, errors"]
    GH --> CACHE["cache.py<br/>disk cache (TTL)"]
    GH --> API[("GitHub REST API")]
    SVC --> MODELS["models.py<br/>Pydantic models"]
    CLI --> HEALTH["health.py<br/>pure scoring rules"]
    HEALTH --> SUM["summary.py<br/>RunSummary"]
    SUM --> FMT["formats.py<br/>table / JSON / Markdown"]
    CLI --> CFG["config.py<br/>config.toml + env"]
```

One run: **fetch** (`service` + `github`) → **score** (`health`, no I/O) → **summarise** (`summary`)
→ **render** (`formats`). Each step can be tested on its own.

### Design decisions

- **Pure scoring.** `health.py` never touches the network or the clock; the current time is passed in.
  Every rule is tested with made-up data, with no mocking needed.
- **Concurrency with limits.** Within one repo, the release, pull requests and CI run are fetched at the
  same time (`asyncio.TaskGroup`). Across repos, an `asyncio.Semaphore` caps how many run at once.
  A repo that fails becomes an error entry instead of cancelling the others.
- **Retries only where they help.** Network errors and 5xx answers are retried with exponential
  backoff (0.5 s, 1 s). A 404 or 401 is never retried.
- **Cache 200 and 404 answers, never errors.** "This repo has no releases" is worth remembering;
  "GitHub timed out" is not.
- **One data model, many formats.** All renderers read the same `RunSummary`, so table, JSON and
  Markdown can't disagree. The JSON output is that Pydantic model, serialised.
- **No `--token` flag.** Tokens passed as arguments end up in shell history and process lists.
- **REST, not GraphQL (for now).** It's easier to learn, mock and paginate. The trade-off: the
  pull-request list is about 1 MB per 100 PRs uncompressed. Smaller downloads are on the roadmap.

More detail: [docs/SPEC.md](docs/SPEC.md).

## Development

```bash
git clone https://github.com/yirubal/repopulse && cd repopulse
uv sync
uv run pytest            # tests (offline: GitHub is mocked with respx)
uv run ruff check        # lint
uv run ruff format       # format
uv run mypy              # strict type check
```

CI runs lint, format check, type check, tests (80% coverage minimum) and a package build on every
pull request, on Python 3.12 and 3.14. Pushing a tag like `v0.2.0` builds the package and publishes a
GitHub Release.

`scripts/bench.py` compares sequential and concurrent fetching against the real API.
`scripts/screenshot.py` regenerates `docs/demo.svg`.

## Similar tools

repopulse is a learning project, and good tools already exist in this space:

| Tool | Focus | Difference from repopulse |
|---|---|---|
| [OpenSSF Scorecard](https://github.com/ossf/scorecard) | Security practices (branch protection, signed releases, dependency pinning), scored 0–10 per check | The industry standard for supply-chain security; repopulse looks at day-to-day maintenance instead |
| [CLOMonitor](https://clomonitor.io) (CNCF) | Project best practices across a whole organisation | A hosted dashboard for many projects; repopulse is a personal terminal tool |
| [Is It Maintained?](https://isitmaintained.com) | Issue resolution time and the share of open issues | A website for one project at a time |
| [gh-score](https://pypi.org/project/gh-score/), [repo-health](https://pypi.org/project/repo-health/) | Repository scoring CLIs | Very similar idea, with different signals and weights |
| GitHub **Insights → Pulse** / **Community Standards** | Built-in activity summary and checklist | One repo at a time, in the browser, with no score, comparison or CI gate |

What repopulse focuses on: **maintenance signals** (stale PRs, CI on the default branch, release and
push age), **comparing many repos at once**, a **saved watchlist**, and **`--fail-under` as a CI gate**,
with JSON and Markdown output for automation.

## Roadmap

- Smaller downloads (Search API counts or GraphQL) for repos with many pull requests
- ETag conditional requests (a 304 doesn't count against the rate limit)
- `status --live`: a dashboard that refreshes itself
- Expose `repo` and `compare` as MCP tools
