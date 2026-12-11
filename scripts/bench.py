"""Measure how much concurrency helps: fetch the same repos one-at-a-time, then all at once.

Run:  uv run python scripts/bench.py
It talks to the real GitHub API (about 4 requests per repo per round).
"""

import asyncio
import time

from repopulse.auth import resolve_token
from repopulse.github import GitHubClient
from repopulse.models import RepoRef
from repopulse.service import fetch_many

REPOS = [
    "encode/httpx",
    "psf/requests",
    "aio-libs/aiohttp",
    "pallets/flask",
    "fastapi/fastapi",
    "pydantic/pydantic",
    "fastapi/typer",
    "Textualize/rich",
]


async def timed_round(concurrency: int, token: str | None) -> float:
    refs = [RepoRef.parse(name) for name in REPOS]
    async with GitHubClient(token) as github:
        start = time.perf_counter()
        results = await fetch_many(github, refs, max_concurrency=concurrency)
        elapsed = time.perf_counter() - start
    failed = sum(1 for r in results if r.error)
    note = f" ({failed} failed)" if failed else ""
    print(f"  concurrency={concurrency:<2}  {elapsed:6.1f} s{note}")
    return elapsed


async def main() -> None:
    token = resolve_token()
    print(f"Fetching {len(REPOS)} repos:")
    one_at_a_time = await timed_round(1, token)
    all_at_once = await timed_round(8, token)
    print(f"Speed-up: {one_at_a_time / all_at_once:.1f}x")


if __name__ == "__main__":
    asyncio.run(main())
