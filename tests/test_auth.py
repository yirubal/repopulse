import subprocess
from typing import Any

import pytest

from repopulse import auth


def test_env_var_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "from-env")
    assert auth.resolve_token() == "from-env"


def test_falls_back_to_gh_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(auth.shutil, "which", lambda _: "/usr/bin/gh")

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, stdout="from-gh\n", stderr="")

    monkeypatch.setattr(auth.subprocess, "run", fake_run)
    assert auth.resolve_token() == "from-gh"


def test_no_gh_means_anonymous(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(auth.shutil, "which", lambda _: None)
    assert auth.resolve_token() is None


def test_gh_not_logged_in_means_anonymous(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(auth.shutil, "which", lambda _: "/usr/bin/gh")

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="not logged in")

    monkeypatch.setattr(auth.subprocess, "run", fake_run)
    assert auth.resolve_token() is None
