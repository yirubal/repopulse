"""Shared test helpers (pytest loads this file automatically)."""

import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Any:
    """Read a recorded GitHub API answer from tests/fixtures/."""
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
def repo_json() -> Any:
    return load_fixture("repo_httpx.json")
