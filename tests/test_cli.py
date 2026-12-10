from typer.testing import CliRunner

from repopulse import __version__
from repopulse.cli import app

runner = CliRunner()


def test_version_prints_version_and_exits_ok() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output
