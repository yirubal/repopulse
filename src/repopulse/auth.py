"""Find a GitHub token without the user ever typing it on the command line."""

import os
import shutil
import subprocess


def resolve_token() -> str | None:
    """Return a token, or None to use GitHub anonymously (60 requests/hour).

    Order: the GITHUB_TOKEN environment variable, then the GitHub CLI (`gh auth token`).
    The token is only kept in memory; we never print, log or save it.
    """
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token

    if shutil.which("gh") is None:  # GitHub CLI not installed
        return None
    try:
        result = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    token = result.stdout.strip()
    return token if result.returncode == 0 and token else None
