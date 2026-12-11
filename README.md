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

Exit codes: `0` ok · `2` bad input · `3` GitHub/API problem (any repo that could not be fetched).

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
