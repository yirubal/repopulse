"""Make the README screenshot (docs/demo.svg) from real GitHub data.

Run:  uv run python scripts/screenshot.py
Uses the normal disk cache, so re-running after a network hiccup is cheap.
"""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from rich.console import Console

from repopulse import config, health
from repopulse.auth import resolve_token
from repopulse.cache import DiskCache
from repopulse.formats import TableRenderer
from repopulse.github import GitHubClient
from repopulse.models import RepoRef
from repopulse.service import fetch_many
from repopulse.summary import build_run

REPOS = ["pallets/flask", "pallets/click", "pallets/jinja", "yirubal/repopulse"]
OUT = Path(__file__).parent.parent / "docs" / "demo.svg"


async def main() -> None:
    cache = DiskCache(config.cache_dir(), ttl_seconds=3600)
    refs = [RepoRef.parse(name) for name in REPOS]
    async with GitHubClient(resolve_token(), cache=cache) as github:
        results = await fetch_many(github, refs)

    failed = [r for r in results if r.error]
    if failed:
        raise SystemExit(f"Some repos failed, run again: {[str(r.ref) for r in failed]}")

    now = datetime.now(UTC)
    t = health.Thresholds()
    scored = [(r.snapshot, health.score(r.snapshot, now, t)) for r in results if r.snapshot]
    run = build_run(scored, [], now, t)

    console = Console(record=True, width=92)
    console.print("[bold green]$[/] repopulse compare " + " ".join(REPOS))
    console.print(TableRenderer().render(run, detailed=False))
    console.print()
    console.print(f"[bold green]$[/] repopulse repo {run.repos[0].full_name}")
    console.print(
        TableRenderer().render(run.model_copy(update={"repos": run.repos[:1]}), detailed=True)
    )
    console.save_svg(str(OUT), title="repopulse")
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
