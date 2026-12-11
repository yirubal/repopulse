"""Orchestration: decides *what* to fetch and *in which order* (the "manager")."""

import asyncio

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
