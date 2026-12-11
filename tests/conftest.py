"""Shared test helpers (pytest loads this file automatically)."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from repopulse.models import PullRequest, Release, Repo, Snapshot, WorkflowRun

FIXTURES = Path(__file__).parent / "fixtures"
REPO_PATH = "/repos/encode/httpx"


def load_fixture(name: str) -> Any:
    """Read a recorded GitHub API answer from tests/fixtures/."""
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def repo_json() -> Any:
    return load_fixture("repo_httpx.json")


@pytest.fixture
def github_api(respx_mock: respx.MockRouter) -> respx.MockRouter:
    """A fake GitHub that answers every endpoint for encode/httpx with recorded data."""
    ok = httpx.Response
    respx_mock.get(path=REPO_PATH).mock(return_value=ok(200, json=load_fixture("repo_httpx.json")))
    respx_mock.get(path=f"{REPO_PATH}/releases/latest").mock(
        return_value=ok(200, json=load_fixture("release_httpx.json"))
    )
    respx_mock.get(path=f"{REPO_PATH}/pulls").mock(
        return_value=ok(200, json=load_fixture("prs_httpx.json"))
    )
    respx_mock.get(path=f"{REPO_PATH}/actions/runs").mock(
        return_value=ok(200, json=load_fixture("runs_httpx.json"))
    )
    return respx_mock


# ---- builders for made-up data (used by the health tests) ----

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


def make_repo(**overrides: Any) -> Repo:
    data: dict[str, Any] = {
        "full_name": "acme/widget",
        "html_url": "https://github.com/acme/widget",
        "stargazers_count": 10,
        "forks_count": 1,
        "open_issues_count": 5,
        "archived": False,
        "default_branch": "main",
        "pushed_at": NOW.isoformat(),
        "license": {"name": "MIT License", "spdx_id": "MIT"},
    }
    data.update(overrides)
    return Repo.model_validate(data)


def make_snapshot(
    *,
    repo: Repo | None = None,
    release: Release | None = None,
    prs: list[PullRequest] | None = None,
    ci: WorkflowRun | None = None,
    capped: bool = False,
) -> Snapshot:
    return Snapshot(
        repo=repo or make_repo(),
        latest_release=release,
        open_prs=prs or [],
        open_prs_capped=capped,
        latest_ci_run=ci,
    )


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Retries must not really sleep in tests. Returns the list of requested delays."""
    delays: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("repopulse.retry._sleep", fake_sleep)
    return delays


@pytest.fixture(autouse=True)
def isolated_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point the config file and cache at a temporary folder for every test.

    Without this, tests would read and write YOUR real ~/.config and ~/.cache.
    """
    monkeypatch.setattr("repopulse.config.config_dir", lambda: tmp_path / "config")
    monkeypatch.setattr("repopulse.config.cache_dir", lambda: tmp_path / "cache")
    for name in list(os.environ):
        if name.startswith("REPOPULSE_"):
            monkeypatch.delenv(name)
    return tmp_path
