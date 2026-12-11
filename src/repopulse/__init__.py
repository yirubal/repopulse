"""repopulse: check the health (the "pulse") of GitHub repositories."""

from importlib.metadata import PackageNotFoundError, version

try:
    # Single source of truth: the version in pyproject.toml (read from the installed package).
    __version__ = version("repopulse")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0.0.0+unknown"
