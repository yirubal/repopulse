from typing import Any

import httpx
import pytest
import respx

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
