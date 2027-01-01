"""The screen on which the curator approves what will be written for a source."""

import sys
import termios
from contextlib import nullcontext
from pathlib import Path
from typing import NamedTuple

import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from exocampus.source.book_title import TitleEvidence
from exocampus.source.chapter_level import (
    MODEL,
    TIME_LIMIT,
    ChapterLevelInference,
    InferenceError,
)
from exocampus.source.chapters import ChapterFile, divide_book
from exocampus.source.epub import Book
from exocampus.source.source_id import is_valid_source_id, propose_source_id
from exocampus.source.store import SourceStore

# A title can contain what rich would take for markup, such as "[bold]" or ":key:".
_console = Console(stderr=True, markup=False, emoji=False, highlight=False)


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
    epub: Path,
    book: Book,
    source_id: str | None,
    chapter_level: int | None,
    store: SourceStore,
) -> Approval:
    """Let the curator settle the ID, and then approve how the book is divided.

    `epub` is the path that `book` was read from. `source_id` must be valid and free
    in `store` for the book. When it is `None`, the curator accepts a proposed ID or
    types one. When `chapter_level` is `None`, a model infers it meanwhile, which sends
    the table of contents to its provider even if the curator then cancels. If the
    model fails, the curator chooses the level. The curator then sees the files, and
    can change the level until they are right.
    The approved ID is valid and free for the book. Nothing is written. Raises
    `typer.Abort` when the curator cancels. Call it only when `can_ask()`.
    """
    _show_book(book)
    _show("Nothing is written until you accept the files.", "dim")
    inferred_level = None
    inference = ChapterLevelInference(book.toc) if chapter_level is None else None
    with inference or nullcontext():
        if source_id is None:
            source_id = _ask_for_id(epub, book, store)
        if inference is not None:
            inferred_level = _wait_for_level(inference)
    if chapter_level is None:
        chapter_level = inferred_level or _ask_for_level(book)

    while True:
        chapter_files = divide_book(book, chapter_level)
        _show_files(chapter_files)
        _show_id(source_id, epub)
        _show_level(book, chapter_level, is_inferred=chapter_level == inferred_level)
        choices = {"Enter": "Accept and write the files"}
        levels = range(1, len(book.toc_level_sizes) + 1)
        others = [str(level) for level in levels if level != chapter_level]
        if others:
            choices[", ".join(others)] = "Change the chapter level"
        _show_choices(choices)
        while (answer := _ask(">")) not in ("", *others):
            _show(f"{answer!r} is not one of the choices.", "yellow")
        if answer == "":
            return Approval(source_id, chapter_level, chapter_files)
        chapter_level = int(answer)


def _show_book(book: Book) -> None:
    """Show what the EPUB tells about the book, and on what each value rests.

    A subtitle that the title in the EPUB lacks can still exist, so it is unknown.
    """
    title = book.title
    is_divided = title.evidence is not TitleEvidence.NOTHING
    main = ("✓" if is_divided else "?", title.main, title.evidence.value)
    if not title.full:
        main = ("?", "unknown", "the EPUB states no title")
    subtitle = ("✓", title.subtitle, "")
    if not title.subtitle:
        subtitle = ("?", "unknown", "the EPUB shows none")
    isbn = ("✓", book.isbn, "")
    if not book.isbn:
        isbn = ("?", "unknown", "the metadata of the EPUB holds no valid ISBN")

    table = Table(box=None, show_header=False, padding=(0, 1))
    table.add_column(style="bold", no_wrap=True)
    table.add_column(no_wrap=True)
    table.add_column(overflow="fold")
    rows = [("Main title", main), ("Subtitle", subtitle), ("ISBN", isbn)]
    for name, (mark, value, reason) in rows:
        colour = "green" if mark == "✓" else "yellow"
        table.add_row(name, Text(mark, colour), Text(value, colour))
        if reason:
            table.add_row("", "", Text(reason, "dim"))
    _console.print(Panel(table, title="Book", title_align="left", expand=False))


def _show_files(chapter_files: list[ChapterFile]) -> None:
    table = Table(
        box=box.SIMPLE_HEAD,
        header_style="bold",
        caption="Spaces and line breaks are not counted.",
        caption_justify="left",
    )
    table.add_column("File", style="cyan", no_wrap=True)
    table.add_column("Characters", justify="right", no_wrap=True)
    table.add_column("Table-of-contents entry", overflow="fold")
    for file in chapter_files:
        title = "(text before the first entry)" if file.title is None else file.title
        table.add_row(file.name, f"{_count_characters(file):,}", title)
    _console.print(table)


def _show_id(source_id: str, epub: Path) -> None:
    matches = "  (matches the file name)" if epub.stem == source_id else ""
    _show(f"\nSource ID:      {source_id}{matches}", "bold green")


def _show_level(book: Book, chapter_level: int, *, is_inferred: bool) -> None:
    origin = f"  (inferred by {MODEL})" if is_inferred else ""
    _show(f"Chapter level:  {chapter_level}{origin}", "bold green")
    if len(book.toc_level_sizes) > 1:
        _show_levels(book, chapter_level)


def _show_levels(book: Book, chapter_level: int | None = None) -> None:
    for level, size in enumerate(book.toc_level_sizes, 1):
        chosen = level == chapter_level
        _show(
            f"  Level {level}: {size} {'entry' if size == 1 else 'entries'}"
            + ("  (chapters)" if chosen else ""),
            "green" if chosen else "",
        )


def _show_choices(choices: dict[str, str]) -> None:
    """Show what the curator can type and what it does. Cancelling is always added."""
    table = Table(box=None, show_header=False, padding=(0, 2))
    table.add_column(style="bold cyan", no_wrap=True)
    table.add_column()
    for typed, effect in choices.items():
        table.add_row(typed, effect)
    table.add_row("q, exit, Ctrl-C", "Cancel")
    _console.print()
    _console.print(table)


def _count_characters(file: ChapterFile) -> int:
    return sum(map(len, "".join(file.text.itertext()).split()))


def _ask_for_id(epub: Path, book: Book, store: SourceStore) -> str:
    """Propose an ID if possible, and ask until there is one that is valid and free."""
    proposed = propose_source_id(book.title.main)
    if proposed is None:
        _show("\nNo source ID can be made from the title.", "yellow")
    elif not _check_id(proposed, book, store):
        proposed = None
    if proposed is None:
        _show_choices({"any text": "Use it as the source ID"})
    else:
        _show_id(proposed, epub)
        _show_choices(
            {
                "Enter": "Accept this source ID",
                "any other text": "Use it as the source ID instead",
            }
        )
    while True:
        answer = _ask(">")
        if answer == "" and proposed is not None:
            return proposed
        if _check_id(answer, book, store):
            return answer


def _check_id(source_id: str, book: Book, store: SourceStore) -> bool:
    """Tell whether the ID is valid and the book can have it, and show why if not."""
    if not is_valid_source_id(source_id):
        _show(
            f"{source_id!r} is not a source ID. "
            "Use only lowercase ASCII letters, digits and hyphens.",
            "yellow",
        )
        return False
    conflict = store.find_conflict(source_id, book.epub)
    if conflict is None:
        return True
    _show(
        f"\nThe source ID {source_id} is already in use by {conflict}\n"
        "If that is the same book, cancel. If not, type another ID.",
        "yellow",
    )
    return False


def _wait_for_level(inference: ChapterLevelInference) -> int | None:
    """Return the level that the model infers, or `None` after showing why it failed."""
    if inference.is_running():
        _show(
            f"\nWaiting for {MODEL} to infer the chapter level, "
            f"for up to {TIME_LIMIT} seconds...",
            "dim",
        )
    try:
        return inference.wait()
    except InferenceError as error:
        _show(f"The model could not infer the chapter level: {error}.", "yellow")
        return None
    finally:
        # An Enter typed while waiting would accept files that are not shown yet.
        termios.tcflush(sys.stdin, termios.TCIFLUSH)


def _ask_for_level(book: Book) -> int:
    """Ask until the curator types a level that the table of contents has."""
    levels = len(book.toc_level_sizes)
    _show("\nAt which level of the table of contents are the chapters?")
    _show_levels(book)
    while True:
        answer = _ask(f"Chapter level (1-{levels}):")
        if answer.isdecimal() and 1 <= int(answer) <= levels:
            return int(answer)
        _show(f"Type a number from 1 to {levels}.", "yellow")


def _ask(question: str) -> str:
    """Return the line that the curator types, without surrounding whitespace.

    Raises `typer.Abort` when the curator cancels instead.
    """
    # Not input() or a prompt of a library: they write a part of it to stdout.
    _console.print(f"{question} ", style="bold", end="", soft_wrap=True)
    # Erasing a character in a terminal can leave bytes that are not valid UTF-8.
    line = sys.stdin.buffer.readline().decode("utf-8", "replace")
    answer = line.strip()
    if not line.endswith("\n") or answer.lower() in ("q", "exit"):  # No "\n": Ctrl-D
        raise typer.Abort
    return answer


def _show(text: str, style: str = "") -> None:
    """Print `text` without breaking its lines, so that paths can be copied."""
    _console.print(text, style=style, soft_wrap=True)
