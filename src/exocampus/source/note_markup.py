"""Recognizes the footnotes that an EPUB marks with `epub:type` or `role`."""

import re
from collections.abc import Set
from xml.etree import ElementTree

from lxml import etree

from exocampus.source.epub import EPUB_TYPE
from exocampus.source.xhtml import is_link_in_book

# Values of `epub:type` and `role`.
NOTE_REFERENCES = {"noteref", "doc-noteref"}
BACK_LINKS = {"backlink", "doc-backlink"}
SINGLE_NOTES = {"footnote", "endnote", "rearnote", "doc-footnote", "doc-endnote"}
# Single notes, and the elements around several.
NOTES = SINGLE_NOTES | {"footnotes", "endnotes", "rearnotes", "doc-endnotes"}

# Such as "1", "[1]", "1, 2", "*", "a", "iv", "注1", "Note 1" and the arrow of a back
# link. Some books open a note from a word of the sentence, which has to be kept.
_NOTE_NUMBER = re.compile(
    r"\W*(note|[訳原脚]?[注註])?"
    r"[\W\d⁰¹²³⁴-⁹①-⑳]*"
    r"([a-z]|(xl|l?x{0,3})(ix|iv|v?i{0,3}))?\W*",
    re.IGNORECASE,
)


def read_types(element: etree._Element | ElementTree.Element) -> set[str]:
    """Return the values of `epub:type` and `role` of an element."""
    return set(f"{element.get(EPUB_TYPE, '')} {element.get('role', '')}".split())


def is_note_link(types: Set[str], href: str, text: str, *, is_in_note: bool) -> bool:
    """Tell whether an element is the number of a footnote or a link back to it.

    Its text is then notation, which Markdown replaces with its own. `types` holds the
    values of `epub:type` and `role` of the element, `href` its link, as written in
    the book or as an address, or nothing, and `text` all text in it. `is_in_note`
    tells whether the element is inside one with a type of `NOTES`.
    """
    if not types.isdisjoint(BACK_LINKS):
        return True
    is_link_to_place = "#" in href and is_link_in_book(href)
    if types.isdisjoint(NOTE_REFERENCES) and not (is_in_note and is_link_to_place):
        return False
    return _NOTE_NUMBER.fullmatch(text) is not None
