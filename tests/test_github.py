from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from repopulse.cache import DiskCache
from repopulse.errors import (
    AuthError,
    GitHubAPIError,
    NetworkError,
    RateLimitError,
    RepoNotFoundError,
)
from repopulse.github import API_URL, GitHubClient
from repopulse.models import RepoRef

REF = RepoRef.parse("encode/httpx")
URL = f"{API_URL}/repos/encode/httpx"


async def test_get_repo_success(respx_mock: respx.MockRouter, repo_json: Any) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(200, json=repo_json))
    async with GitHubClient("secret-token") as github:
        repo = await github.get_repo(REF)
    assert repo.full_name == "encode/httpx"
    sent = route.calls.last.request
    assert sent.headers["Authorization"] == "Bearer secret-token"


async def test_no_token_sends_no_auth_header(respx_mock: respx.MockRouter, repo_json: Any) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(200, json=repo_json))
    async with GitHubClient(None) as github:
        await github.get_repo(REF)
    assert "Authorization" not in route.calls.last.request.headers


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(404), RepoNotFoundError),
        (httpx.Response(401), AuthError),
        (
            httpx.Response(
                403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1800000000"}
            ),
            RateLimitError,
        ),
        (httpx.Response(500), GitHubAPIError),
    ],
)
async def test_error_answers_become_our_errors(
    respx_mock: respx.MockRouter, response: httpx.Response, error: type[Exception]
) -> None:
    respx_mock.get(URL).mock(return_value=response)
    async with GitHubClient() as github:
        with pytest.raises(error):
            await github.get_repo(REF)


async def test_timeout_becomes_network_error(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    async with GitHubClient() as github:
        with pytest.raises(NetworkError, match="did not answer in time"):
            await github.get_repo(REF)


def _pr_json(number: int) -> dict[str, object]:
    return {
        "number": number,
        "title": f"PR {number}",
        "updated_at": "2026-12-01T00:00:00Z",
        "html_url": f"https://github.com/encode/httpx/pull/{number}",
    }


def _page(numbers: list[int], next_page: int | None) -> httpx.Response:
    headers = {}
    if next_page is not None:
        headers["Link"] = f'<{URL}/pulls?state=open&per_page=100&page={next_page}>; rel="next"'
    return httpx.Response(200, json=[_pr_json(n) for n in numbers], headers=headers)


async def test_pagination_follows_link_headers(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(path="/repos/encode/httpx/pulls").mock(
        side_effect=[_page([1, 2], 2), _page([3, 4], 3), _page([5], None)]
    )
    async with GitHubClient() as github:
        prs = await github.list_open_prs(REF)
    assert [p.number for p in prs] == [1, 2, 3, 4, 5]
    assert route.call_count == 3
    assert route.calls[2].request.url.params["page"] == "3"


async def test_pagination_stops_at_max_pages(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(path="/repos/encode/httpx/pulls").mock(
        side_effect=[_page([n], n + 1) for n in range(1, 10)]
    )
    async with GitHubClient() as github:
        prs = await github.list_open_prs(REF, limit=200)  # 200 / 100 per page = 2 pages
    assert len(prs) == 2
    assert route.call_count == 2


async def test_server_error_is_retried_then_succeeds(
    respx_mock: respx.MockRouter, repo_json: Any
) -> None:
    route = respx_mock.get(URL).mock(
        side_effect=[httpx.Response(502), httpx.Response(200, json=repo_json)]
    )
    async with GitHubClient() as github:
        repo = await github.get_repo(REF)
    assert repo.full_name == "encode/httpx"
    assert route.call_count == 2


async def test_dropped_connection_is_retried(respx_mock: respx.MockRouter, repo_json: Any) -> None:
    # The exact failure we saw on a slow network during M2.
    route = respx_mock.get(URL).mock(
        side_effect=[
            httpx.RemoteProtocolError("Server disconnected"),
            httpx.Response(200, json=repo_json),
        ]
    )
    async with GitHubClient() as github:
        await github.get_repo(REF)
    assert route.call_count == 2


async def test_not_found_is_not_retried(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(404))
    async with GitHubClient() as github:
        with pytest.raises(RepoNotFoundError):
            await github.get_repo(REF)
    assert route.call_count == 1


async def test_cache_avoids_second_request(
    respx_mock: respx.MockRouter, repo_json: Any, tmp_path: Path
) -> None:
    route = respx_mock.get(URL).mock(return_value=httpx.Response(200, json=repo_json))
    cache = DiskCache(tmp_path, ttl_seconds=600)
    async with GitHubClient(cache=cache) as github:
        first = await github.get_repo(REF)
    async with GitHubClient(cache=cache) as github:  # a new run, same cache
        second = await github.get_repo(REF)
    assert first == second
    assert route.call_count == 1


async def test_cached_404_is_remembered(respx_mock: respx.MockRouter, tmp_path: Path) -> None:
    route = respx_mock.get(f"{URL}/releases/latest").mock(return_value=httpx.Response(404))
    cache = DiskCache(tmp_path, ttl_seconds=600)
    async with GitHubClient(cache=cache) as github:
        assert await github.get_latest_release(REF) is None
        assert await github.get_latest_release(REF) is None
    assert route.call_count == 1


async def test_errors_are_not_cached(
    respx_mock: respx.MockRouter, repo_json: Any, tmp_path: Path
) -> None:
    route = respx_mock.get(URL).mock(
        side_effect=[httpx.Response(500)] * 3 + [httpx.Response(200, json=repo_json)]
    )
    cache = DiskCache(tmp_path, ttl_seconds=600)
    async with GitHubClient(cache=cache) as github:
        with pytest.raises(GitHubAPIError):
            await github.get_repo(REF)  # 3 attempts, all 500
        await github.get_repo(REF)  # tries GitHub again instead of a cached error
    assert route.call_count == 4


async def test_pagination_works_from_cache(respx_mock: respx.MockRouter, tmp_path: Path) -> None:
    route = respx_mock.get(path="/repos/encode/httpx/pulls").mock(
        side_effect=[_page([1, 2], 2), _page([3], None)]
    )
    cache = DiskCache(tmp_path, ttl_seconds=600)
    async with GitHubClient(cache=cache) as github:
        first = await github.list_open_prs(REF)
        second = await github.list_open_prs(REF)  # both pages come from the cache
    assert [p.number for p in second] == [p.number for p in first] == [1, 2, 3]
    assert route.call_count == 2
