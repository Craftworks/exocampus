"""The `exocampus source` commands."""

from pathlib import Path
from typing import Annotated

import typer

from exocampus.config import find_data_directory, load_config
from exocampus.errors import CuratorError
from exocampus.source.chapters import divide_book
from exocampus.source.epub import read_epub
from exocampus.source.markdown_conversion import convert_to_markdown
from exocampus.source.source_id import is_valid_source_id
from exocampus.source.store import SourceStore

app = typer.Typer(no_args_is_help=True)


@app.callback()
def source() -> None:
    """Work with the books that principles are based on."""


@app.command()
def add(
    epub: Annotated[Path, typer.Argument(help="The DRM-free EPUB of the book.")],
    source_id: Annotated[
        str | None,
        typer.Option(
            "--id",
            help="The permanent ID of the source: lowercase ASCII letters, "
            "digits and hyphens.",
        ),
    ] = None,
) -> None:
    """Add a source to Exogram from an EPUB, and keep a copy of the EPUB.

    The copy is exocampus/sources/<source ID>.epub in $XDG_DATA_HOME, by default
    ~/.local/share. A failed run leaves Exogram as it was.
    """
    store = SourceStore(load_config(), find_data_directory())
    if source_id is None:
        raise CuratorError("The source has no ID.\nGive one with --id.")
    if not is_valid_source_id(source_id):
        raise CuratorError(
            f"{source_id!r} is not a source ID.\n"
            "Use only lowercase ASCII letters, digits and hyphens in --id."
        )
    book = read_epub(epub)
    if any(entry.children for entry in book.toc):
        raise CuratorError(
            f"The table of contents of {epub} has several levels.\n"
            "Choose another book: only a table of contents with one level is supported."
        )
    markdown_files = convert_to_markdown(divide_book(book))
    directory = store.save(
        source_id,
        epub=epub,
        epub_sha256=book.sha256,
        language=book.language,
        chapter_level=1,
        markdown_files=markdown_files,
    )
    typer.echo(f"Wrote {len(markdown_files)} chapter files to {directory}")
