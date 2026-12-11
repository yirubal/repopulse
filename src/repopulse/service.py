"""Orchestration: decides *what* to fetch and *in which order* (the "manager")."""

import asyncio
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from repopulse.errors import RepopulseError
from repopulse.github import GitHubClient
from repopulse.models import RepoRef, Snapshot

PR_LIMIT = 1000


async def fetch_snapshot(github: GitHubClient, ref: RepoRef) -> Snapshot:
    """Fetch everything we need about one repo.

    Step 1 (alone): the repo itself, because we need its default branch name and
    a 404 here should stop us immediately.
    Step 2 (at the same time): release, open PRs and the latest CI run. They don't
    depend on each other, so we start all three and wait for all of them.
    """
    repo = await github.get_repo(ref)

    try:
        async with asyncio.TaskGroup() as tg:
            release_task = tg.create_task(github.get_latest_release(ref))
            prs_task = tg.create_task(github.list_open_prs(ref, limit=PR_LIMIT))
            ci_task = tg.create_task(github.get_latest_ci_run(ref, repo.default_branch))
    except ExceptionGroup as group:
        # If one task fails, TaskGroup cancels the others and wraps the error(s) in an
        # ExceptionGroup. Our callers expect a single normal error, so we unwrap the first.
        raise group.exceptions[0] from group

    prs = prs_task.result()
    return Snapshot(
        repo=repo,
        latest_release=release_task.result(),
        open_prs=prs,
        open_prs_capped=len(prs) >= PR_LIMIT,
        latest_ci_run=ci_task.result(),
    )


@dataclass(frozen=True)
class FetchResult:
    """The outcome for one repo: either a snapshot or the error that stopped us."""

    ref: RepoRef
    snapshot: Snapshot | None = None
    error: RepopulseError | None = None


async def fetch_many(
    github: GitHubClient,
    refs: Iterable[RepoRef],
    *,
    max_concurrency: int = 8,
    on_done: Callable[[RepoRef], None] | None = None,
) -> list[FetchResult]:
    """Fetch snapshots for many repos at once, at most `max_concurrency` at a time.

    - Duplicates are removed (order is kept).
    - One repo failing (e.g. a typo -> 404) does NOT stop the others: its error is
      stored in its FetchResult instead.
    - `on_done` is called after each repo finishes (the CLI uses it to move a progress bar).
    """
    unique = list(dict.fromkeys(refs))  # dict keys keep insertion order and drop duplicates
    # A Semaphore is a counter of free "seats". `async with semaphore` takes a seat
    # (waiting if none are free) and gives it back at the end of the block.
    semaphore = asyncio.Semaphore(max_concurrency)

    async def fetch_one(ref: RepoRef) -> FetchResult:
        async with semaphore:
            try:
                result = FetchResult(ref, snapshot=await fetch_snapshot(github, ref))
            except RepopulseError as exc:
                # Catch it HERE: if it escaped, TaskGroup would cancel every other repo.
                result = FetchResult(ref, error=exc)
        if on_done is not None:
            on_done(ref)
        return result

    async with asyncio.TaskGroup() as tg:
        tasks = [tg.create_task(fetch_one(ref)) for ref in unique]
    return [task.result() for task in tasks]  # same order as the input
