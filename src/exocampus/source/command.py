"""The `exocampus source` commands."""

from pathlib import Path
from typing import Annotated

import typer

from exocampus.config import find_data_directory, load_config
from exocampus.errors import CuratorError
from exocampus.source.approval import ask_for_approval, can_ask
from exocampus.source.chapters import divide_book
from exocampus.source.epub import Book, read_epub
from exocampus.source.markdown_conversion import convert_to_markdown
from exocampus.source.source_id import is_valid_source_id
from exocampus.source.store import SourceStore
from exocampus.source.text_comparison import TextDifference, find_text_difference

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

    Before writing, the command compares the converted text with the EPUB, and stops
    when text was lost or changed. It refuses an EPUB with DRM, without a table of
    contents or without a language, and one whose table of contents points to a place
    that an existing file does not have. It only warns about an entry that points to a
    missing file, and about entries that are not in reading order.

    The copy is exocampus/sources/<source ID>.epub in $XDG_DATA_HOME, by default
    ~/.local/share. A failed run leaves Exogram as it was. If the command is killed
    while it replaces a text, the next run puts the old text back.

    Without --id, or without --toc-depth for a table of contents with several
    levels, the command shows what it will write and asks for your approval. Without
    --toc-depth it first lets a model infer the chapter level from a table of contents
    with several levels: it runs Claude Code, which sends the table of contents, but
    not the text, to Anthropic. If that fails, you choose the level.

    For an EPUB that is already added, under whatever file name, the command writes
    the text again without asking, and replaces everything in the directory of the
    source. It keeps the ID, and the chapter level unless you give another one with
    --toc-depth.
    """
    store = SourceStore(load_config(), find_data_directory())
    if source_id is not None and not is_valid_source_id(source_id):
        raise CuratorError(
            f"{source_id!r} is not a source ID.\n"
            "Use only lowercase ASCII letters, digits and hyphens in --id."
        )
    book = read_epub(epub)
    for warning in book.warnings:
        typer.echo(f"Warning: {warning}", err=True)
    added = store.find_by_epub(book.epub)
    if added is not None:
        if source_id not in (None, added.source_id):
            raise CuratorError(
                f"{epub} is already added as {added.source_id}, so it cannot get the "
                f"ID {source_id}.\n"
                "Nothing was changed. To write its text again, leave out --id."
            )
        source_id = added.source_id
        if toc_depth is None:
            toc_depth = added.chapter_level
    if source_id is not None:
        store.check_id_is_free(source_id, book.epub)
    chapter_level = _settle_chapter_level(epub, book, toc_depth)
    if source_id is None or chapter_level is None:
        if not can_ask():
            raise _describe_missing_options(epub, book, source_id, chapter_level)
        source_id, chapter_level, chapter_files = ask_for_approval(
            epub, book, source_id, chapter_level, store
        )
    else:
        chapter_files = divide_book(book, chapter_level)
    markdown_files = convert_to_markdown(chapter_files)
    difference = find_text_difference(book, markdown_files)
    if difference is not None:
        raise _describe_difference(epub, difference)
    directory = store.save(
        source_id,
        epub=book.epub,
        language=book.language,
        chapter_level=chapter_level,
        markdown_files=markdown_files,
    )
    typer.echo(f"Wrote {len(markdown_files)} chapter files to {directory}")


def _settle_chapter_level(
    epub: Path, book: Book, toc_depth: int | None
) -> int | None:
    """Return the given level or the only one, or `None` when there is a choice."""
    levels = len(book.toc_level_sizes)
    if toc_depth is None:
        return 1 if levels == 1 else None
    if 1 <= toc_depth <= levels:
        return toc_depth
    choice = f"from 1 to {levels}" if levels > 1 else "as 1, or leave it out"
    raise CuratorError(
        f"The table of contents of {epub} has no level {toc_depth}.\n"
        f"Give the level of the chapters with --toc-depth, {choice}."
    )


def _describe_difference(epub: Path, difference: TextDifference) -> CuratorError:
    """Return the error for a text that the conversion has changed."""
    return CuratorError(
        f"The converted text of {epub} does not match the EPUB. Nothing was written.\n"
        f"The first difference is in {difference.epub.file} in the EPUB:\n"
        f"  {difference.epub.text}\n"
        f"The converted text in {difference.markdown.file or 'Markdown'} is:\n"
        f"  {difference.markdown.text}\n"
        "Exocampus cannot convert this place without changing its text. Look at it in "
        "the EPUB, then correct the EPUB, or report how the place is marked up as a "
        "bug in Exocampus."
    )


def _describe_missing_options(
    epub: Path, book: Book, source_id: str | None, chapter_level: int | None
) -> CuratorError:
    """Return the error for a run that lacks options and cannot ask for them."""
    lines = []
    if source_id is None:
        lines.append("The source has no ID. Give one with --id.")
    if chapter_level is None:
        lines.append(
            f"The table of contents of {epub} has several levels. Give the level of "
            f"the chapters with --toc-depth, from 1 to {len(book.toc_level_sizes)}."
        )
    lines.append("Or run the command in a terminal, where it can ask you.")
    return CuratorError("\n".join(lines))
