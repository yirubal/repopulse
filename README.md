# repopulse

![CI](https://github.com/yirubal/repopulse/actions/workflows/ci.yml/badge.svg)

**Check the health — the "pulse" — of GitHub repositories from your terminal.**

Is a library still maintained? Are pull requests waiting weeks for review? Is CI on `main` red?
`repopulse` answers in one command, for one repo or many at once.

> 🚧 Work in progress — v0.1 under construction. See [docs/SPEC.md](docs/SPEC.md) for the plan.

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
