import json
from datetime import timedelta

from rich.panel import Panel
from rich.table import Table

from repopulse.errors import RepoNotFoundError
from repopulse.formats import JsonRenderer, MarkdownRenderer, TableRenderer
from repopulse.health import Thresholds, score
from repopulse.models import PullRequest, Release, RepoRef, WorkflowRun
from repopulse.summary import RunSummary, build_run
from tests.conftest import NOW, make_repo, make_snapshot


def sample_run() -> RunSummary:
    """Two repos (one healthy, one not) plus one repo that failed."""
    healthy = make_snapshot(
        repo=make_repo(full_name="acme/good", html_url="https://github.com/acme/good"),
        release=Release(tag_name="v2", published_at=NOW - timedelta(days=3), html_url="https://x"),
        ci=WorkflowRun(conclusion="success", html_url="https://x", created_at=NOW),
    )
    stale_pr = PullRequest(
        number=1, title="t", updated_at=NOW - timedelta(days=60), html_url="https://x"
    )
    unhealthy = make_snapshot(
        repo=make_repo(
            full_name="acme/bad",
            description="Uses | pipes",
            pushed_at=(NOW - timedelta(days=400)).isoformat(),
        ),
        prs=[stale_pr],
        ci=WorkflowRun(conclusion="failure", html_url="https://x", created_at=NOW),
    )
    scored = [(s, score(s, NOW)) for s in (unhealthy, healthy)]
    errors = [(RepoRef.parse("acme/missing"), RepoNotFoundError("Repo | gone"))]
    return build_run(scored, errors, NOW, Thresholds())


def test_build_run_sorts_healthiest_first_and_keeps_errors() -> None:
    run = sample_run()
    assert [r.full_name for r in run.repos] == ["acme/good", "acme/bad"]
    assert run.repos[1].stale_prs == 1
    assert run.errors[0].repo == "acme/missing"


def test_json_round_trips_through_the_model() -> None:
    text = JsonRenderer().render(sample_run(), detailed=False)
    data = json.loads(text)  # valid JSON
    assert data["repos"][0]["full_name"] == "acme/good"
    assert data["repos"][1]["ci"]["conclusion"] == "failure"
    assert RunSummary.model_validate_json(text) == sample_run()  # documented, stable shape


def test_markdown_report() -> None:
    md = MarkdownRenderer().render(sample_run(), detailed=False)
    assert md.startswith("# Repository health")
    assert "| 1 | [acme/good](https://github.com/acme/good) | 🟢 100 |" in md
    assert "## acme/bad:" in md
    assert "❌ CI failing on main" in md
    assert "## Could not check" in md
    assert "Repo \\| gone" in md  # pipes escaped so they can't break a table


def test_markdown_has_one_table_row_per_repo() -> None:
    md = MarkdownRenderer().render(sample_run(), detailed=False)
    rows = [line for line in md.splitlines() if line.startswith("| ") and "acme/" in line]
    assert len(rows) == 2


def test_table_renderer_picks_panel_or_table() -> None:
    run = sample_run()
    assert isinstance(TableRenderer().render(run, detailed=False), Table)
    detailed = TableRenderer().render(run, detailed=True)
    assert all(isinstance(item, Panel) for item in detailed.renderables)  # type: ignore[attr-defined]
