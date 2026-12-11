import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from typer.testing import CliRunner

from repopulse import __version__, cli
from repopulse.cli import app
from repopulse.github import API_URL
from tests.conftest import load_fixture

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


def test_repo_command_shows_summary(github_api: respx.MockRouter, repo_json: Any) -> None:
    result = runner.invoke(app, ["repo", "encode/httpx"])
    assert result.exit_code == 0
    assert "encode/httpx" in result.stdout
    assert f"{repo_json['stargazers_count']:,}" in result.stdout
    assert "Health score:" in result.stdout


def test_repo_command_not_found_exits_3(respx_mock: respx.MockRouter) -> None:
    respx_mock.get(URL).mock(return_value=httpx.Response(404))
    result = runner.invoke(app, ["repo", "encode/httpx"])
    assert result.exit_code == 3
    assert "was not found" in result.stderr


def test_repo_command_bad_input_exits_2() -> None:
    result = runner.invoke(app, ["repo", "not-a-repo"])
    assert result.exit_code == 2


def test_anonymous_mode_warns(
    monkeypatch: pytest.MonkeyPatch, github_api: respx.MockRouter
) -> None:
    monkeypatch.setattr(cli, "resolve_token", lambda: None)
    result = runner.invoke(app, ["repo", "encode/httpx"])
    assert result.exit_code == 0
    assert "anonymous mode" in result.stderr


def test_compare_shows_table(github_api: respx.MockRouter) -> None:
    result = runner.invoke(app, ["compare", "encode/httpx"])
    assert result.exit_code == 0
    assert "Repository health" in result.stdout
    assert "encode/httpx" in result.stdout


def test_compare_partial_failure_still_shows_good_repos(github_api: respx.MockRouter) -> None:
    github_api.get(path="/repos/nobody/nothing").mock(return_value=httpx.Response(404))
    result = runner.invoke(app, ["compare", "encode/httpx", "nobody/nothing"])
    assert result.exit_code == 3  # something failed -> scripts can notice
    assert "encode/httpx" in result.stdout  # ...but the good repo is still reported
    assert "nobody/nothing" in result.stderr
    assert "was not found" in result.stderr


def test_compare_bad_input_exits_2() -> None:
    result = runner.invoke(app, ["compare", "encode/httpx", "oops"])
    assert result.exit_code == 2


# ---- watchlist / status / cache ----


def test_watchlist_add_show_remove() -> None:
    result = runner.invoke(app, ["watchlist", "add", "encode/httpx", "psf/requests"])
    assert result.exit_code == 0
    assert "+ encode/httpx" in result.stdout

    result = runner.invoke(app, ["watchlist", "add", "https://github.com/encode/httpx"])
    assert "already on the list" in result.stdout

    result = runner.invoke(app, ["watchlist", "show"])
    assert "1. encode/httpx" in result.stdout
    assert "2. psf/requests" in result.stdout

    result = runner.invoke(app, ["watchlist", "remove", "psf/requests", "x/y"])
    assert "- psf/requests" in result.stdout
    assert "was not on the list" in result.stdout


def test_status_with_empty_watchlist_exits_2() -> None:
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 2
    assert "watchlist is empty" in result.stderr


def test_status_checks_the_watchlist(github_api: respx.MockRouter) -> None:
    runner.invoke(app, ["watchlist", "add", "encode/httpx"])
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "encode/httpx" in result.stdout


@pytest.mark.parametrize(("threshold", "exit_code"), [(0, 0), (90, 1)])
def test_status_fail_under(github_api: respx.MockRouter, threshold: int, exit_code: int) -> None:
    # Failing CI costs 25 points, so the score is at most 75 whatever the date is.
    failed_run = {
        "workflow_runs": [
            {**load_fixture("runs_httpx.json")["workflow_runs"][0], "conclusion": "failure"}
        ]
    }
    github_api.get(path="/repos/encode/httpx/actions/runs").mock(
        return_value=httpx.Response(200, json=failed_run)
    )
    runner.invoke(app, ["watchlist", "add", "encode/httpx"])
    result = runner.invoke(app, ["status", "--fail-under", str(threshold)])
    assert result.exit_code == exit_code


def test_second_run_uses_cache_and_no_cache_skips_it(github_api: respx.MockRouter) -> None:
    repo_route = github_api.routes[0]
    runner.invoke(app, ["repo", "encode/httpx"])
    runner.invoke(app, ["repo", "encode/httpx"])
    assert repo_route.call_count == 1  # second run answered from the cache
    runner.invoke(app, ["--no-cache", "repo", "encode/httpx"])
    assert repo_route.call_count == 2


def test_cache_clear(github_api: respx.MockRouter) -> None:
    runner.invoke(app, ["repo", "encode/httpx"])
    result = runner.invoke(app, ["cache", "clear"])
    assert result.exit_code == 0
    assert "Removed 4 saved answers" in result.stdout


def test_broken_config_exits_2(isolated_dirs: Path) -> None:
    (isolated_dirs / "config").mkdir()
    (isolated_dirs / "config" / "config.toml").write_text("stale_pr_dayz = 7")
    result = runner.invoke(app, ["watchlist", "show"])
    assert result.exit_code == 2
    assert "stale_pr_dayz" in result.stderr


# ---- output formats ----


def test_repo_json_output_is_valid_json(github_api: respx.MockRouter) -> None:
    result = runner.invoke(app, ["repo", "encode/httpx", "--format", "json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)  # stdout must be ONLY the JSON
    assert data["repos"][0]["full_name"] == "encode/httpx"
    assert data["errors"] == []


def test_compare_json_includes_errors(github_api: respx.MockRouter) -> None:
    github_api.get(path="/repos/nobody/nothing").mock(return_value=httpx.Response(404))
    result = runner.invoke(app, ["compare", "encode/httpx", "nobody/nothing", "-f", "json"])
    assert result.exit_code == 3
    data = json.loads(result.stdout)
    assert [r["full_name"] for r in data["repos"]] == ["encode/httpx"]
    assert data["errors"][0]["repo"] == "nobody/nothing"


def test_markdown_to_file(github_api: respx.MockRouter, tmp_path: Path) -> None:
    out = tmp_path / "report.md"
    result = runner.invoke(app, ["compare", "encode/httpx", "-f", "markdown", "-o", str(out)])
    assert result.exit_code == 0
    assert result.stdout == ""  # nothing on screen: it went to the file
    assert "Wrote" in result.stderr
    assert out.read_text().startswith("# Repository health")


def test_table_to_file_has_no_colour_codes(github_api: respx.MockRouter, tmp_path: Path) -> None:
    out = tmp_path / "report.txt"
    result = runner.invoke(app, ["repo", "encode/httpx", "-o", str(out)])
    assert result.exit_code == 0
    text = out.read_text()
    assert "encode/httpx" in text
    assert "\x1b[" not in text  # no terminal colour escape codes


def test_unwritable_out_path_exits_2(github_api: respx.MockRouter, tmp_path: Path) -> None:
    out = tmp_path / "no-such-folder" / "report.md"
    result = runner.invoke(app, ["repo", "encode/httpx", "-f", "markdown", "-o", str(out)])
    assert result.exit_code == 2
    assert "could not write" in result.stderr


def test_unknown_format_exits_2() -> None:
    result = runner.invoke(app, ["repo", "encode/httpx", "-f", "yaml"])
    assert result.exit_code == 2


def test_python_dash_m_works() -> None:
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "repopulse", "--version"], capture_output=True, text=True
    )
    assert result.returncode == 0
    assert result.stdout.strip() == f"repopulse {__version__}"
