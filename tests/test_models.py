from typing import Any

import pytest

from repopulse.models import Repo, RepoRef


@pytest.mark.parametrize(
    "text",
    [
        "encode/httpx",
        "  encode/httpx  ",
        "https://github.com/encode/httpx",
        "https://github.com/encode/httpx/",
        "https://github.com/encode/httpx.git",
    ],
)
def test_repo_ref_accepts_common_forms(text: str) -> None:
    ref = RepoRef.parse(text)
    assert (ref.owner, ref.name) == ("encode", "httpx")
    assert str(ref) == "encode/httpx"


@pytest.mark.parametrize("text", ["", "httpx", "a/b/c", "https://gitlab.com/a/b", "own er/x"])
def test_repo_ref_rejects_garbage(text: str) -> None:
    with pytest.raises(ValueError, match="not a GitHub repository"):
        RepoRef.parse(text)


def test_repo_ref_is_hashable_and_comparable() -> None:
    # frozen models can live in sets: duplicates collapse.
    refs = {RepoRef.parse("encode/httpx"), RepoRef.parse("https://github.com/encode/httpx")}
    assert len(refs) == 1


def test_repo_parses_real_github_answer(repo_json: Any) -> None:
    repo = Repo.model_validate(repo_json)
    assert repo.full_name == "encode/httpx"
    assert repo.stars == repo_json["stargazers_count"]  # alias mapping works
    assert repo.license is not None and repo.license.spdx_id == "BSD-3-Clause"
    assert repo.pushed_at is not None and repo.pushed_at.tzinfo is not None
