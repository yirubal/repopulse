from pathlib import Path

import pytest

from repopulse import config
from repopulse.errors import ConfigError
from repopulse.models import RepoRef


def refs(*names: str) -> list[RepoRef]:
    return [RepoRef.parse(n) for n in names]


def test_defaults_when_no_file(tmp_path: Path) -> None:
    settings = config.load_settings(tmp_path / "missing.toml")
    assert settings.watchlist == []
    assert settings.stale_pr_days == 14
    assert settings.thresholds.stale_pr_days == 14


def test_file_values_are_used(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('stale_pr_days = 7\nwatchlist = ["https://github.com/encode/httpx"]\n')
    settings = config.load_settings(path)
    assert settings.stale_pr_days == 7
    assert settings.watchlist == ["encode/httpx"]  # URL normalised


def test_env_beats_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "config.toml"
    path.write_text("stale_pr_days = 7\n")
    monkeypatch.setenv("REPOPULSE_STALE_PR_DAYS", "30")
    assert config.load_settings(path).stale_pr_days == 30


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("stale_pr_days = ", "not valid TOML"),
        ("stale_pr_dayz = 7", "stale_pr_dayz"),  # typo is reported, not ignored
        ("stale_pr_days = 0", "stale_pr_days"),  # must be >= 1
        ('watchlist = ["not a repo"]', "watchlist"),
    ],
)
def test_bad_config_gives_clear_error(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(content)
    with pytest.raises(ConfigError, match=message):
        config.load_settings(path)


def test_watchlist_add_and_remove_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "config.toml"  # parent folder doesn't exist yet
    assert config.add_to_watchlist(refs("a/one", "a/two"), path) == refs("a/one", "a/two")
    assert config.add_to_watchlist(refs("a/two", "a/three"), path) == refs("a/three")
    assert config.load_settings(path).watchlist == ["a/one", "a/two", "a/three"]

    assert config.remove_from_watchlist(refs("a/two", "a/nope"), path) == refs("a/two")
    assert config.load_settings(path).watchlist == ["a/one", "a/three"]


def test_saving_keeps_other_settings(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("stale_pr_days = 3\n")
    config.add_to_watchlist(refs("a/one"), path)
    assert config.load_settings(path).stale_pr_days == 3
