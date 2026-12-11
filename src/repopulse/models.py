"""Data shapes ("forms") for what we send to and receive from GitHub.

Pydantic checks incoming JSON against these classes. If GitHub ever sends
something unexpected, we get a clear error instead of a confusing crash later.
Fields we do not list are simply ignored.
"""

import re
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

# Accepts "owner/name" or "https://github.com/owner/name" (optionally ending in .git or /).
_REF_PATTERN = re.compile(
    r"^(?:https?://github\.com/)?"
    r"(?P<owner>[A-Za-z0-9-]+)/(?P<name>[A-Za-z0-9._-]+?)"
    r"(?:\.git)?/?$"
)


class RepoRef(BaseModel):
    """A pointer to a repository, e.g. encode/httpx."""

    # frozen=True: can't be changed after creation, so it is safe to use in sets/dict keys.
    model_config = ConfigDict(frozen=True)

    owner: str
    name: str

    @classmethod
    def parse(cls, text: str) -> Self:
        """Build a RepoRef from what the user typed. Raises ValueError if it makes no sense."""
        match = _REF_PATTERN.match(text.strip())
        if match is None:
            raise ValueError(
                f"'{text}' is not a GitHub repository. Use OWNER/NAME, e.g. encode/httpx."
            )
        return cls(owner=match["owner"], name=match["name"])

    def __str__(self) -> str:
        return f"{self.owner}/{self.name}"


class License(BaseModel):
    name: str
    spdx_id: str | None = None


class Repo(BaseModel):
    """The parts of GitHub's `GET /repos/{owner}/{name}` answer that we use."""

    full_name: str
    description: str | None = None
    html_url: str
    # alias = the name in GitHub's JSON; the attribute name is what we use in our code.
    stars: int = Field(alias="stargazers_count")
    forks: int = Field(alias="forks_count")
    # Careful: GitHub counts open pull requests as issues too. M2 will split them.
    open_issues_and_prs: int = Field(alias="open_issues_count")
    archived: bool
    default_branch: str
    pushed_at: datetime | None = None
    license: License | None = None


class Release(BaseModel):
    """`GET /repos/{owner}/{name}/releases/latest`"""

    tag_name: str
    name: str | None = None
    published_at: datetime | None = None
    html_url: str


class PullRequest(BaseModel):
    """One item of `GET /repos/{owner}/{name}/pulls`"""

    number: int
    title: str
    updated_at: datetime
    draft: bool = False
    html_url: str


class WorkflowRun(BaseModel):
    """One GitHub Actions run (`GET /repos/{owner}/{name}/actions/runs`)."""

    name: str | None = None
    status: str | None = None  # queued / in_progress / completed
    conclusion: str | None = None  # success / failure / cancelled / ... (None while running)
    html_url: str
    created_at: datetime


class Snapshot(BaseModel):
    """Everything we fetched about one repo, bundled together for scoring and display."""

    repo: Repo
    latest_release: Release | None
    open_prs: list[PullRequest]
    open_prs_capped: bool  # True if the repo has more open PRs than we were willing to fetch
    latest_ci_run: WorkflowRun | None

    @property
    def open_issues(self) -> int | None:
        """Real issues only (GitHub's count includes PRs). None if we could not count all PRs."""
        if self.open_prs_capped:
            return None
        return max(0, self.repo.open_issues_and_prs - len(self.open_prs))
