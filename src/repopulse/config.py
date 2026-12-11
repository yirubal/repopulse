"""Settings: what you saved in the config file, plus temporary overrides from env variables.

The file lives at ~/.config/repopulse/config.toml on Linux (platformdirs picks the right
place on macOS/Windows). Example:

    watchlist = ["encode/httpx", "psf/requests"]
    stale_pr_days = 7

Any setting can be overridden for one run with an environment variable, e.g.
    REPOPULSE_STALE_PR_DAYS=30 repopulse status
"""

import tomllib
from pathlib import Path
from typing import Any

import tomli_w
from platformdirs import user_cache_dir, user_config_dir
from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from repopulse.errors import ConfigError
from repopulse.health import Thresholds
from repopulse.models import RepoRef

APP_NAME = "repopulse"


def config_dir() -> Path:
    return Path(user_config_dir(APP_NAME))


def cache_dir() -> Path:
    return Path(user_cache_dir(APP_NAME))


def config_file() -> Path:
    return config_dir() / "config.toml"


class Settings(BaseSettings):
    # extra="forbid": a typo like `stale_pr_dayz = 7` is reported instead of silently ignored.
    model_config = SettingsConfigDict(env_prefix="REPOPULSE_", extra="forbid")

    watchlist: list[str] = Field(default_factory=list)
    stale_pr_days: int = Field(14, ge=1)
    inactive_days: int = Field(180, ge=1)
    release_stale_days: int = Field(365, ge=1)
    cache_ttl_seconds: int = Field(600, ge=0)  # 0 turns the cache off
    max_concurrency: int = Field(8, ge=1, le=32)

    @field_validator("watchlist")
    @classmethod
    def _normalise_repos(cls, repos: list[str]) -> list[str]:
        # Accept URLs etc. in the file, but store them as plain "owner/name".
        return [str(RepoRef.parse(text)) for text in repos]

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Who wins when the same setting comes from two places? First in this tuple wins:
        # environment variables beat the config file (which we pass in as init values).
        return (env_settings, init_settings)

    @property
    def thresholds(self) -> Thresholds:
        return Thresholds(
            stale_pr_days=self.stale_pr_days,
            inactive_days=self.inactive_days,
            release_stale_days=self.release_stale_days,
        )


def read_file(path: Path | None = None) -> dict[str, Any]:
    """The raw contents of the config file ({} if it doesn't exist yet)."""
    path = path or config_file()
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc


def write_file(data: dict[str, Any], path: Path | None = None) -> None:
    """Save the config file. Written to a temp file first, then swapped in, so a crash
    halfway through can never leave you with a half-written (broken) config."""
    path = path or config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(tomli_w.dumps(data))
    tmp.replace(path)


def load_settings(path: Path | None = None) -> Settings:
    """File + environment, validated. Problems become a ConfigError with a readable message."""
    path = path or config_file()
    try:
        return Settings(**read_file(path))
    except ValidationError as exc:
        problems = "\n".join(
            f"  - {'.'.join(str(part) for part in err['loc']) or 'file'}: {err['msg']}"
            for err in exc.errors()
        )
        raise ConfigError(f"Problem in {path}:\n{problems}") from exc


def add_to_watchlist(refs: list[RepoRef], path: Path | None = None) -> list[RepoRef]:
    """Add repos to the saved watchlist. Returns only the ones that were new."""
    data = read_file(path)
    current: list[str] = data.get("watchlist", [])
    added = [ref for ref in dict.fromkeys(refs) if str(ref) not in current]
    data["watchlist"] = current + [str(ref) for ref in added]
    write_file(data, path)
    return added


def remove_from_watchlist(refs: list[RepoRef], path: Path | None = None) -> list[RepoRef]:
    """Remove repos from the saved watchlist. Returns only the ones that were there."""
    data = read_file(path)
    current: list[str] = data.get("watchlist", [])
    names = {str(ref) for ref in refs}
    removed = [ref for ref in dict.fromkeys(refs) if str(ref) in current]
    data["watchlist"] = [name for name in current if name not in names]
    write_file(data, path)
    return removed
