"""Divides the title that an EPUB states into main title and subtitle."""

import itertools
import re
from dataclasses import dataclass
from enum import Enum

from lxml import etree

# A plain hyphen or colon can also be part of a word, as in "Self-Made" or "1:1".
_SEPARATOR = re.compile(r":\s|：|\s[-–]\s|—")
_WORD = re.compile(r"\w+")
_TITLE_PAGE_ELEMENTS = 500


class TitleEvidence(Enum):
    """What shows where the main title ends."""

    TITLE_PAGE = "the title page shows the subtitle as a text of its own"
    PUNCTUATION = "punctuation in the title separates the subtitle"
    ONE_PIECE = "the title page shows the whole title in one piece"
    NOTHING = "nothing in the EPUB shows whether the title holds a subtitle"


@dataclass(frozen=True)
class BookTitle:
    """The title of a book.

    `full` is the title as the EPUB states it, on one line, and empty when it states
    none. `main` is the part before `subtitle`, without the separator between them.
    `subtitle` is empty when none was found, and `evidence` tells how sure that is.
    """

    full: str
    main: str
    subtitle: str
    evidence: TitleEvidence


def divide_title(full: str, body: etree._Element) -> BookTitle:
    """Divide the title `full` of the book whose text is `body`.

    The title page counts more than punctuation, which can be part of a main title.
    """
    start, is_one_piece = _search_title_page(full, body)
    if start is not None:
        main = full[:start].rstrip(" :：-–—,")
        return BookTitle(full, main, full[start:], TitleEvidence.TITLE_PAGE)
    main, subtitle = split_at_punctuation(full)
    if subtitle:
        return BookTitle(full, main, subtitle, TitleEvidence.PUNCTUATION)
    evidence = TitleEvidence.ONE_PIECE if is_one_piece else TitleEvidence.NOTHING
    return BookTitle(full, full, "", evidence)


def split_at_punctuation(title: str) -> tuple[str, str]:
    """Return the parts before and after the first separator, or `title` and ""."""
    parts = _SEPARATOR.split(title, maxsplit=1)
    return parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""


def _search_title_page(title: str, body: etree._Element) -> tuple[int | None, bool]:
    """Return where the subtitle starts, and whether the title stands in one piece.

    The subtitle is the longest end of `title` that is the whole text of an element.
    Only the first elements count, because the title page is among them. An end of
    one or two words does not, because it can also be a phrase inside the title. An
    element with the whole title, not divided further, shows that there is no such
    part: the start is then `None`.
    """
    words = [(word.start(), word[0].casefold()) for word in _WORD.finditer(title)]
    wanted = [word for _, word in words]

    def count_end(element: etree._Element) -> int:
        """Return how many words the element has if they end the title, or 0."""
        found: list[str] = []
        for text in element.itertext():
            found += _WORD.findall(text.casefold())
            if len(found) > len(wanted):
                return 0
        return len(found) if found and wanted[-len(found) :] == found else 0

    longest = 0
    for element in itertools.islice(body.iter(), _TITLE_PAGE_ELEMENTS):
        length = count_end(element)
        if length < len(wanted):
            longest = max(longest, length)
        elif length and not any(
            2 < count_end(part) < length for part in element.iterdescendants()
        ):
            return None, True
    return (words[-longest][0] if longest > 2 else None), False
