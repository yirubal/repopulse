"""Command-line interface: the "front desk" that reads commands and shows results."""

import typer

from repopulse import __version__

app = typer.Typer(
    help="Check the health (the 'pulse') of GitHub repositories.",
    no_args_is_help=True,
)


def _version_callback(value: bool) -> None:
    # Typer calls this as soon as it sees --version; we print and stop.
    if value:
        typer.echo(f"repopulse {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        help="Show the version and exit.",
        callback=_version_callback,
        is_eager=True,  # handle --version before anything else
    ),
) -> None:
    """Check the health (the 'pulse') of GitHub repositories."""
