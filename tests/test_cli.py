from typing import Any

import httpx
import pytest
import respx
from typer.testing import CliRunner

from repopulse import __version__, cli
from repopulse.cli import app
from repopulse.github import API_URL

runner = CliRunner()
URL = f"{API_URL}/repos/encode/httpx"


@pytest.fixture(autouse=True)
def no_real_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must never use your real GitHub login."""
    monkeypatch.setattr(cli, "resolve_token", lambda: "test-token")


def test_version_prints_version_and_exits_ok() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_repo_command_shows_summary(respx_mock: respx.MockRouter, repo_json: Any) -> None:
    respx_mock.get(URL).mock(return_value=httpx.Response(200, json=repo_json))
    result = runner.invoke(app, ["repo", "encode/httpx"])
    assert result.exit_code == 0
    assert "encode/httpx" in result.stdout
    assert f"{repo_json['stargazers_count']:,}" in result.stdout


def test_repo_command_not_found_exits_3(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(URL).mock(return_value=httpx.Response(404))
    result = runner.invoke(app, ["repo", "encode/httpx"])
    assert result.exit_code == 3
    assert "was not found" in result.stderr


def test_repo_command_bad_input_exits_2() -> None:
    result = runner.invoke(app, ["repo", "not-a-repo"])
    assert result.exit_code == 2


def test_anonymous_mode_warns(
    monkeypatch: pytest.MonkeyPatch, respx_mock: respx.MockRouter, repo_json: Any
) -> None:
    monkeypatch.setattr(cli, "resolve_token", lambda: None)
    respx_mock.get(URL).mock(return_value=httpx.Response(200, json=repo_json))
    result = runner.invoke(app, ["repo", "encode/httpx"])
    assert result.exit_code == 0
    assert "anonymous mode" in result.stderr
