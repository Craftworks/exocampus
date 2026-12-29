"""The `exocampus source` commands."""

from pathlib import Path
from typing import Annotated

import typer

from exocampus.config import load_config
from exocampus.errors import CuratorError

app = typer.Typer(no_args_is_help=True)


@app.callback()
def source() -> None:
    """Work with the books that principles are based on."""


@app.command()
def add(
    epub: Annotated[Path, typer.Argument(help="The DRM-free EPUB of the book.")],
) -> None:
    """Add a source to Exogram from an EPUB."""
    load_config()
    raise CuratorError("Adding a source is not implemented yet. Nothing was written.")
