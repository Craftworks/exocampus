"""Writes strong, emphasized and struck-out text in Markdown."""

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple


class _Notation(NamedTuple):
    sign: str
    tag: str
    opening: str
    closing: str


class Emphasis(Enum):
    """A kind of emphasis, with its notation in Markdown and in HTML."""

    # XML cannot contain these control characters, so the text of a book has none.
    STRONG = _Notation("**", "strong", "\x01", "\x02")
    EMPHASIZED = _Notation("*", "em", "\x03", "\x04")
    STRUCK = _Notation("~~", "s", "\x05", "\x06")


_MARKS = {
    mark: (emphasis.value, mark == emphasis.value.opening)
    for emphasis in Emphasis
    for mark in (emphasis.value.opening, emphasis.value.closing)
}


def mark_emphasis(text: str, emphasis: Emphasis) -> str:
    """Return inline Markdown in which `text` is marked, for `write_emphasis`.

    `text` is not empty and has no space at its edges. It can hold marked text, but of
    other kinds.
    """
    return emphasis.value.opening + text + emphasis.value.closing


def write_emphasis(markdown: str) -> str:
    """Replace the marks with the signs of Markdown, or with HTML tags.

    Whether Markdown reads a sign as emphasis depends on the characters around it, so
    this has to see the whole text. A tag replaces a sign that would be read as text.
    """
    # Every second piece is a mark.
    pieces = re.split(f"([{''.join(_MARKS)}])", markdown)
    marks = _pair_marks(pieces)
    # A tag changes what its neighbours are next to, so look again after a change.
    while True:
        unreadable = [
            mark
            for mark in marks
            if not (mark.is_html or _is_readable(pieces, marks, mark))
        ]
        if not unreadable:
            break
        for mark in unreadable:
            mark.is_html = marks[mark.partner].is_html = True
    for mark in marks:
        pieces[mark.piece] = mark.text
    return "".join(pieces)


@dataclass
class _Mark:
    """One end of marked text.

    `piece` is its index in the pieces of the text. In the list of all marks, `partner`
    is the index of the other end, and `outer` that of the start of the marked text
    around this one, or `None`.
    """

    piece: int
    notation: _Notation
    is_opening: bool
    outer: int | None
    partner: int = -1
    is_html: bool = False

    @property
    def text(self) -> str:
        if not self.is_html:
            return self.notation.sign
        return f"<{'' if self.is_opening else '/'}{self.notation.tag}>"


def _pair_marks(pieces: list[str]) -> list[_Mark]:
    marks: list[_Mark] = []
    open_marks: list[int] = []
    for index in range(1, len(pieces), 2):
        notation, is_opening = _MARKS[pieces[index]]
        partner = -1
        if not is_opening:
            partner = open_marks.pop()
            marks[partner].partner = len(marks)
        outer = open_marks[-1] if open_marks else None
        if is_opening:
            open_marks.append(len(marks))
        marks.append(_Mark(index, notation, is_opening, outer, partner))
    return marks


def _is_readable(pieces: list[str], marks: list[_Mark], mark: _Mark) -> bool:
    """Tell whether Markdown reads the sign of `mark` as an end of emphasis."""
    step = 1 if mark.is_opening else -1
    inside = _find_neighbour(pieces, marks, mark, step)
    outside = _find_neighbour(pieces, marks, mark, -step)
    if inside is None or outside is None:
        return False
    if inside.isspace():
        return False
    if outside.isspace():
        return True
    is_outside_punctuation = _is_punctuation(outside, for_every_reader=True)
    if mark.is_opening and _is_inside_same_sign(marks, mark):
        # Between two letters or two punctuation characters, Markdown would rather
        # take the sign for the end of the emphasis around it.
        return is_outside_punctuation and not _is_punctuation(inside)
    return is_outside_punctuation or not _is_punctuation(inside)


def _is_inside_same_sign(marks: list[_Mark], mark: _Mark) -> bool:
    """Tell whether an open sign around `mark` uses the same character."""
    outer = mark.outer
    while outer is not None:
        around = marks[outer]
        if not around.is_html and around.notation.sign[0] == mark.notation.sign[0]:
            return True
        outer = around.outer
    return False


def _find_neighbour(
    pieces: list[str], marks: list[_Mark], mark: _Mark, step: int
) -> str | None:
    """Return the character before (-1) or after (1) the run of signs with `mark`.

    Return a space at an end of the text. Markdown can read a run of signs in several
    ways when some close emphasis and the next ones open it. So return `None` for one
    that opens, which makes it a tag, and for one that closes the start of that tag.
    """
    edge = 0 if step == 1 else -1
    index = mark.piece // 2
    while True:
        if text := pieces[marks[index].piece + step]:
            return text[edge]
        index += step
        if not 0 <= index < len(marks):
            return " "
        neighbour = marks[index]
        if neighbour.is_html or neighbour.notation.sign[0] != mark.notation.sign[0]:
            return neighbour.text[edge]
        if neighbour.is_opening != mark.is_opening:
            return None if mark.is_opening else "<"


def _is_punctuation(character: str, *, for_every_reader: bool = False) -> bool:
    """Tell whether a reader of Markdown takes the character for punctuation.

    Older readers do not count symbols outside ASCII, such as an arrow.
    """
    category = unicodedata.category(character)[0]
    if category == "S" and for_every_reader:
        return character.isascii()
    return category in "PS"
