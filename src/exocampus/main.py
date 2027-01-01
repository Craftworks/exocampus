"""The entry point of the `exocampus` command."""

from typing import Any

import typer
from typer.core import TyperGroup

from exocampus.errors import CuratorError
from exocampus.source.command import app as source_app


class _CuratorErrorGroup(TyperGroup):
    """Shows a `CuratorError` from any command on stderr, and exits with 1."""

    def invoke(self, ctx: Any) -> Any:  # Typer does not export the type of `ctx`.
        try:
            return super().invoke(ctx)
        except CuratorError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(1) from error


app = typer.Typer(cls=_CuratorErrorGroup, no_args_is_help=True)
app.add_typer(source_app, name="source")


@app.callback()
def exocampus() -> None:
    """Extract claims from sources and form them into principles."""
