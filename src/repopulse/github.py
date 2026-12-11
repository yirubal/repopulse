"""The "messenger": the only part of repopulse that talks to GitHub over the network."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

import httpx

from repopulse import __version__
from repopulse.cache import DiskCache
from repopulse.errors import (
    AuthError,
    GitHubAPIError,
    NetworkError,
    RateLimitError,
    RepoNotFoundError,
    ServerError,
)
from repopulse.models import PullRequest, Release, Repo, RepoRef, WorkflowRun
from repopulse.retry import retry

API_URL = "https://api.github.com"
PAGE_SIZE = 100  # the most items GitHub returns per page
QueryParams = dict[str, str | int]


class GitHubClient:
    """Async GitHub API client. Use it with `async with` so connections get closed:

    async with GitHubClient(token) as github:
        repo = await github.get_repo(RepoRef.parse("encode/httpx"))
    """

    def __init__(
        self,
        token: str | None = None,
        *,
        base_url: str = API_URL,
        timeout: float = 20.0,
        cache: DiskCache | None = None,
    ) -> None:
        self._cache = cache
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": f"repopulse/{__version__}",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        # One AsyncClient for the whole run = connections are reused (faster).
        self._http = httpx.AsyncClient(base_url=base_url, headers=headers, timeout=timeout)

    # --- async context manager: `async with GitHubClient() as github:` ---
    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._http.aclose()  # always runs, even if an error happened inside the block

    # --- public API ---
    async def get_repo(self, ref: RepoRef) -> Repo:
        response = await self._get(f"/repos/{ref.owner}/{ref.name}")
        if response.status_code == 404:
            raise RepoNotFoundError(f"Repository '{ref}' was not found (or it is private).")
        self._raise_for_unexpected(response)
        return Repo.model_validate(response.json())

    async def get_latest_release(self, ref: RepoRef) -> Release | None:
        """The newest published release, or None if the repo has never made one."""
        response = await self._get(f"/repos/{ref.owner}/{ref.name}/releases/latest")
        if response.status_code == 404:  # 404 here just means "no releases yet"
            return None
        self._raise_for_unexpected(response)
        return Release.model_validate(response.json())

    async def list_open_prs(self, ref: RepoRef, *, limit: int = 1000) -> list[PullRequest]:
        """All open pull requests, up to `limit` (big repos can have thousands)."""
        path = f"/repos/{ref.owner}/{ref.name}/pulls"
        params: QueryParams = {"state": "open", "per_page": PAGE_SIZE}
        max_pages = max(1, limit // PAGE_SIZE)
        return [
            PullRequest.model_validate(item)
            async for item in self.paginate(path, params, max_pages=max_pages)
        ]

    async def get_latest_ci_run(self, ref: RepoRef, branch: str) -> WorkflowRun | None:
        """The most recent GitHub Actions run triggered by a push to `branch`, if any."""
        response = await self._get(
            f"/repos/{ref.owner}/{ref.name}/actions/runs",
            # event=push skips bot jobs (e.g. code-review bots) that aren't the real CI
            params={"branch": branch, "event": "push", "per_page": 1},
        )
        if response.status_code == 404:  # Actions disabled for this repo
            return None
        self._raise_for_unexpected(response)
        runs = response.json().get("workflow_runs", [])
        return WorkflowRun.model_validate(runs[0]) if runs else None

    async def paginate(
        self, path: str, params: QueryParams | None = None, *, max_pages: int = 10
    ) -> AsyncIterator[Any]:
        """Yield every item from a paginated list endpoint, one page at a time.

        This is an *async generator*: the caller writes `async for item in github.paginate(...)`
        and we only fetch the next page when they have consumed the current one.
        GitHub tells us where the next page is in the `Link` response header.
        """
        url: str | None = path
        pages = 0
        while url is not None and pages < max_pages:
            # The "next" URL from GitHub already contains the query string, so params
            # are only sent with the first request.
            response = await self._get(url, params=params if pages == 0 else None)
            self._raise_for_unexpected(response)
            for item in response.json():
                yield item
            pages += 1
            url = response.links.get("next", {}).get("url")

    # --- internals ---
    async def _get(self, path: str, params: QueryParams | None = None) -> httpx.Response:
        """GET a path, using the disk cache when we have one.

        Only 200 (data) and 404 ("doesn't exist", e.g. no releases) answers are cached;
        errors are never remembered, so the next run tries again.
        """
        url = self._http.build_request("GET", path, params=params).url
        key = str(url)  # the full URL incl. query string; the token is a header, not in here
        if self._cache is not None:
            cached = self._cache.get(key)
            if cached is not None:
                return httpx.Response(
                    cached["status"],
                    content=cached["body"].encode(),
                    headers=cached["headers"],
                    request=httpx.Request("GET", url),
                )

        response = await self._send(path, params)

        if self._cache is not None and response.status_code in (200, 404):
            # Keep the Link header: pagination needs it to find the next page.
            headers = {"link": response.headers["link"]} if "link" in response.headers else {}
            self._cache.set(
                key, {"status": response.status_code, "headers": headers, "body": response.text}
            )
        return response

    @retry(attempts=3, base_delay=0.5)  # network blips and 5xx answers get 2 more tries
    async def _send(self, path: str, params: QueryParams | None = None) -> httpx.Response:
        """Really ask GitHub; turn low-level failures into our own friendly errors."""
        try:
            response = await self._http.get(path, params=params)
        except httpx.TimeoutException as exc:
            raise NetworkError("GitHub did not answer in time. Try again.") from exc
        except httpx.HTTPError as exc:
            raise NetworkError(f"Could not reach GitHub ({exc.__class__.__name__}).") from exc

        if response.status_code == 401:
            raise AuthError("GitHub rejected the token. Run `gh auth login` again.")
        if (
            response.status_code in (403, 429)
            and response.headers.get("x-ratelimit-remaining") == "0"
        ):
            reset = int(response.headers.get("x-ratelimit-reset", "0"))
            raise RateLimitError(datetime.fromtimestamp(reset, tz=UTC))
        if response.status_code >= 500:
            raise ServerError(f"GitHub had a server problem ({response.status_code}).")
        return response

    @staticmethod
    def _raise_for_unexpected(response: httpx.Response) -> None:
        if response.is_error:
            raise GitHubAPIError(f"GitHub answered {response.status_code} for {response.url}.")
