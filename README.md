# repopulse

![CI](https://github.com/yirubal/repopulse/actions/workflows/ci.yml/badge.svg)

**Check the health — the "pulse" — of GitHub repositories from your terminal.**

Is a library still maintained? Are pull requests waiting weeks for review? Is CI on `main` red?
`repopulse` answers in one command, for one repo or many at once.

> 🚧 Work in progress — v0.1 under construction. See [docs/SPEC.md](docs/SPEC.md) for the plan.

## Usage

```bash
# One repo: facts, health score out of 100, and what's wrong
repopulse repo encode/httpx

# Several repos side by side, healthiest first
repopulse compare encode/httpx psf/requests aio-libs/aiohttp pallets/flask
```

```
┏━━━┳━━━━━━━━━━━━━━━━━━┳━━━━━━━┳━━━━━━━━┳━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┳━━━━┓
┃ # ┃ Repo             ┃ Score ┃  Stars ┃ Pushed ┃ Release ┃ Open PRs ┃ Stale PRs ┃ CI ┃
┡━━━╇━━━━━━━━━━━━━━━━━━╇━━━━━━━╇━━━━━━━━╇━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━╇━━━━┩
│ 1 │ pallets/flask    │    91 │ 74,701 │    1mo │     9mo │        3 │         3 │ ✔  │
│ 2 │ psf/requests     │    75 │ 54,893 │     3d │     7mo │       87 │        74 │ ✔  │
│ 3 │ encode/httpx     │    75 │ 16,081 │    14d │     14d │      133 │        84 │ ✔  │
│ 4 │ aio-libs/aiohttp │    75 │ 16,637 │     9h │     2mo │      224 │        86 │ ✔  │
└───┴──────────────────┴───────┴────────┴────────┴─────────┴──────────┴───────────┴────┘
```

### Output formats

Every command accepts `--format/-f table|json|markdown` and `--out/-o FILE`:

```bash
repopulse status -f markdown -o report.md           # a report for a README, issue or Slack
repopulse repo encode/httpx -f json | jq '.repos[0].score'
```

The JSON shape is the same for one repo or many: `{tool, generated_at, repos: [...], errors: [...]}`,
with repos ordered healthiest first. Results go to stdout; progress and warnings go to stderr,
so piping is always safe. Colours are turned off automatically when output isn't a terminal
or when `NO_COLOR` is set.

### Watchlist and CI gate

```bash
repopulse watchlist add encode/httpx psf/requests   # saved in your config file
repopulse watchlist show
repopulse status                     # check every repo on the watchlist
repopulse status --fail-under 70     # exit code 1 if any repo scores below 70
```

### Cache

GitHub answers are saved for 10 minutes, so repeat runs are instant and don't use up your rate limit
(on a slow connection: 0.9 s from the cache vs 70 s from GitHub).

```bash
repopulse --no-cache repo encode/httpx   # ignore saved answers for this run
repopulse cache clear                    # delete all saved answers
```

### Configuration

`~/.config/repopulse/config.toml` (Linux; `repopulse watchlist show` prints the exact path):

```toml
watchlist = ["encode/httpx", "psf/requests"]
stale_pr_days = 14        # a PR untouched this long counts as stale
inactive_days = 180       # no pushes for this long = inactive
release_stale_days = 365  # latest release older than this = stale
cache_ttl_seconds = 600   # 0 turns the cache off
max_concurrency = 8       # repos fetched at the same time
```

Any setting can be overridden for one run with an environment variable: `REPOPULSE_STALE_PR_DAYS=30 repopulse status`.

Exit codes: `0` ok · `1` a repo scored below `--fail-under` · `2` bad input or config · `3` GitHub/API problem.

Authentication: repopulse uses `GITHUB_TOKEN` if set, otherwise your GitHub CLI login (`gh auth login`),
otherwise anonymous mode (60 requests/hour). The token is never printed or stored.

## Install (development)

```bash
git clone https://github.com/yirubal/repopulse
cd repopulse
uv sync
uv run repopulse --version
```

## Development

```bash
uv run pytest        # tests
uv run ruff check    # lint
uv run mypy          # type check
```

## Tech stack

Python 3.12+ · Typer · Rich · httpx (asyncio) · Pydantic v2 · pytest · GitHub Actions
