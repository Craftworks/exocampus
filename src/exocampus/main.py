"""The entry point of the `exocampus` command."""

import typer

app = typer.Typer(no_args_is_help=True)


@app.callback()
def exocampus() -> None:
    """Extract claims from sources and form them into principles."""
