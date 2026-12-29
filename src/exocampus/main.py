"""The entry point of the `exocampus` command."""

import sys

import typer

from exocampus.errors import CuratorError
from exocampus.source.command import app as source_app

app = typer.Typer(no_args_is_help=True)
app.add_typer(source_app, name="source")


@app.callback()
def exocampus() -> None:
    """Extract claims from sources and form them into principles."""


def main() -> None:
    """Run the command, and exit with 1 after showing an error for the curator."""
    try:
        app()
    except CuratorError as error:
        typer.echo(f"Error: {error}", err=True)
        sys.exit(1)
