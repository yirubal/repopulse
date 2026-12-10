"""The "messenger": the only part of repopulse that talks to GitHub over the network."""

from datetime import UTC, datetime
from types import TracebackType
from typing import Self

import httpx

from repopulse import __version__
from repopulse.errors import (
    AuthError,
    GitHubAPIError,
    NetworkError,
    RateLimitError,
    RepoNotFoundError,
)
from repopulse.models import Repo, RepoRef

API_URL = "https://api.github.com"


class GitHubClient:
    """Async GitHub API client. Use it with `async with` so connections get closed:

    async with GitHubClient(token) as github:
        repo = await github.get_repo(RepoRef.parse("encode/httpx"))
    """

    def __init__(
        self, token: str | None = None, *, base_url: str = API_URL, timeout: float = 10.0
    ) -> None:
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

    # --- internals ---
    async def _get(self, path: str) -> httpx.Response:
        """GET a path; turn low-level failures into our own friendly errors."""
        try:
            response = await self._http.get(path)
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
        return response

    @staticmethod
    def _raise_for_unexpected(response: httpx.Response) -> None:
        if response.is_error:
            raise GitHubAPIError(f"GitHub answered {response.status_code} for {response.url}.")
