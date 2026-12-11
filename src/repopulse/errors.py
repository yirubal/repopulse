"""Our own error types. Each one knows which exit code the CLI should use.

Exit codes (see docs/SPEC.md):
    0 ok · 1 health check failed · 2 usage error · 3 GitHub/API error
"""

from datetime import datetime


class RepopulseError(Exception):
    """Base class: catching this catches every error the tool raises on purpose."""

    exit_code = 3


class RepoNotFoundError(RepopulseError):
    """GitHub answered 404: the repo does not exist, or it is private."""


class AuthError(RepopulseError):
    """GitHub rejected our token (401)."""


class RateLimitError(RepopulseError):
    """We used up our request allowance; it refills at `reset_at`."""

    def __init__(self, reset_at: datetime) -> None:
        self.reset_at = reset_at
        super().__init__(
            f"GitHub rate limit reached. It resets at {reset_at:%H:%M} UTC. "
            "Log in with `gh auth login` (or set GITHUB_TOKEN) for a higher limit."
        )


class NetworkError(RepopulseError):
    """We could not reach GitHub at all (offline, DNS, timeout)."""


class GitHubAPIError(RepopulseError):
    """Any other unexpected answer from GitHub."""


class ServerError(GitHubAPIError):
    """GitHub itself had a problem (5xx). Usually temporary, so worth retrying."""


class ConfigError(RepopulseError):
    """The config file is broken (bad TOML, unknown setting, invalid value)."""

    exit_code = 2
