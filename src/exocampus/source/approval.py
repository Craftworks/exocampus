"""The screen on which the curator approves what will be written for a source."""

import sys
from typing import NamedTuple

import typer

from exocampus.source.chapters import ChapterFile, divide_book
from exocampus.source.epub import Book
from exocampus.source.source_id import is_valid_source_id, propose_source_id
from exocampus.source.store import SourceStore


class Approval(NamedTuple):
    """What the curator approved.

    `chapter_files` is the book divided at `chapter_level`.
    """

    source_id: str
    chapter_level: int
    chapter_files: list[ChapterFile]


def can_ask() -> bool:
    """Tell whether the curator can see the screen, on stderr, and answer on stdin."""
    return sys.stdin.isatty() and sys.stderr.isatty()


def ask_for_approval(
    book: Book, source_id: str | None, chapter_level: int | None, store: SourceStore
) -> Approval:
    """Show what will be written until the curator accepts it, with any changes.

    `source_id` must be valid and free in `store` for the book. When it is `None`,
    the screen proposes an ID, or asks for one when it can propose none that is
    free. When `chapter_level` is `None`, the curator chooses it before the files are
    shown. The approved ID is valid and free for the book. Nothing is written. Raises
    `typer.Abort` when the curator cancels. Call it only when `can_ask()`.
    """
    _show(f"{book.title or 'A book without a title'}\n")
    _show("Press Ctrl-C at any time to cancel. Nothing is written until you accept.")
    if source_id is None:
        source_id = propose_source_id(book.title.removesuffix(book.subtitle))
        if source_id is None:
            _show("\nNo source ID can be made from the title.")
        if source_id is None or not _check_id(source_id, book, store):
            source_id = _ask_for_id(book, store)
    if chapter_level is None:
        chapter_level = _ask_for_level(book)

    chapter_files = divide_book(book, chapter_level)
    has_levels = len(book.toc_level_sizes) > 1
    while True:
        _show_plan(book, source_id, chapter_level, chapter_files)
        _show(
            "\nPress Enter to accept, or type i to change the ID"
            + (" or l to change the level." if has_levels else ".")
        )
        answer = _ask(">")
        if answer == "":
            return Approval(source_id, chapter_level, chapter_files)
        if answer == "i":
            source_id = _ask_for_id(book, store)
        elif answer == "l" and has_levels:
            chapter_level = _ask_for_level(book)
            chapter_files = divide_book(book, chapter_level)
        else:
            _show(f"{answer!r} is not one of the choices.")


def _show_plan(
    book: Book, source_id: str, chapter_level: int, chapter_files: list[ChapterFile]
) -> None:
    """Show the files first: a long list must not push the rest off the screen."""
    _show("\nFile     Characters  Table-of-contents entry")
    for file in chapter_files:
        title = "(text before the first entry)" if file.title is None else file.title
        _show(f"{file.name:7}  {_count_characters(file):10}  {title}")
    _show("Spaces and line breaks are not counted.")
    _show(f"\nSource ID:      {source_id}")
    _show(f"Chapter level:  {chapter_level}")
    if len(book.toc_level_sizes) > 1:
        _show_levels(book, chapter_level)


def _show_levels(book: Book, chapter_level: int | None = None) -> None:
    for level, size in enumerate(book.toc_level_sizes, 1):
        chosen = "  (chapters)" if level == chapter_level else ""
        _show(f"  Level {level}: {size} {'entry' if size == 1 else 'entries'}{chosen}")


def _count_characters(file: ChapterFile) -> int:
    return sum(map(len, "".join(file.text.itertext()).split()))


def _ask_for_id(book: Book, store: SourceStore) -> str:
    """Ask until the curator types an ID that is valid and free."""
    while True:
        source_id = _ask("Source ID:")
        if not is_valid_source_id(source_id):
            _show("Use only lowercase ASCII letters, digits and hyphens.")
        elif _check_id(source_id, book, store):
            return source_id


def _check_id(source_id: str, book: Book, store: SourceStore) -> bool:
    """Tell whether the book can have the ID, and show what uses it if not."""
    conflict = store.find_conflict(source_id, book.epub)
    if conflict is None:
        return True
    _show(
        f"\nThe source ID {source_id} is already in use by {conflict}\n"
        "If that is the same book, cancel with Ctrl-C. If not, type another ID."
    )
    return False


def _ask_for_level(book: Book) -> int:
    """Ask until the curator types a level that the table of contents has."""
    levels = len(book.toc_level_sizes)
    _show("\nAt which level of the table of contents are the chapters?")
    _show_levels(book)
    while True:
        answer = _ask(f"Chapter level (1-{levels}):")
        if answer.isdecimal() and 1 <= int(answer) <= levels:
            return int(answer)
        _show(f"Type a number from 1 to {levels}.")


def _ask(question: str) -> str:
    """Return the line that the curator types, without surrounding whitespace."""
    # Not input() or typer.prompt(): they write a part of the prompt to stdout.
    typer.echo(f"{question} ", err=True, nl=False)
    # Erasing a character in a terminal can leave bytes that are not valid UTF-8.
    line = sys.stdin.buffer.readline().decode("utf-8", "replace")
    if not line.endswith("\n"):  # Ctrl-D
        raise typer.Abort
    return line.strip()


def _show(text: str) -> None:
    typer.echo(text, err=True)
