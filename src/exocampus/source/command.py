"""The `exocampus source` commands."""

from pathlib import Path
from typing import Annotated

import typer

from exocampus.config import find_data_directory, load_config
from exocampus.errors import CuratorError
from exocampus.source.chapters import divide_book
from exocampus.source.epub import Book, read_epub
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
    toc_depth: Annotated[
        int | None,
        typer.Option(
            "--toc-depth",
            help="The level of the table of contents at which the chapters are. "
            "The outermost level is 1.",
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
    chapter_level = _choose_chapter_level(epub, book, toc_depth)
    markdown_files = convert_to_markdown(divide_book(book, chapter_level))
    directory = store.save(
        source_id,
        epub=book.epub,
        language=book.language,
        chapter_level=chapter_level,
        markdown_files=markdown_files,
    )
    typer.echo(f"Wrote {len(markdown_files)} chapter files to {directory}")


def _choose_chapter_level(epub: Path, book: Book, toc_depth: int | None) -> int:
    """Return the level that the curator gave, or the only one that there is."""
    levels = book.toc_levels
    if toc_depth is None and levels == 1:
        return 1
    if toc_depth is not None and 1 <= toc_depth <= levels:
        return toc_depth
    problem = "several levels" if toc_depth is None else f"no level {toc_depth}"
    choice = f"from 1 to {levels}" if levels > 1 else "as 1, or leave it out"
    raise CuratorError(
        f"The table of contents of {epub} has {problem}.\n"
        f"Give the level of the chapters with --toc-depth, {choice}."
    )
