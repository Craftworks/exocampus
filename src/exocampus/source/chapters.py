"""Divides the text of a book into chapter files."""

from dataclasses import dataclass

from lxml import etree

from exocampus.source.epub import XHTML, Book

_LINE_TAGS = [f"{XHTML}{name}" for name in ("p", "h1", "h2", "h3", "h4", "h5", "h6")]


@dataclass(frozen=True)
class ChapterFile:
    """The content of one chapter file.

    `name` is the file name, such as `001.md`. `text` is an XHTML `<body>` that
    shares nothing with the book it came from.
    """

    name: str
    text: etree._Element


def divide_book(book: Book) -> list[ChapterFile]:
    """Divide the text into one file per place that the outermost entries point to.

    The files are in reading order, and each runs to the start of the next one.
    Together they hold the whole text of the book. Text before the first entry
    is in `000.md`, which is left out when there is no such text. Entries below
    the outermost level do not divide the text.
    """
    starts = {
        _find_start(entry.target) for entry in book.toc if entry.target is not None
    }
    texts = _divide(book.body, starts)
    first = 0 if "".join(texts[0].itertext()).strip() else 1
    return [
        ChapterFile(f"{number:03}.md", text)
        for number, text in enumerate(texts)
        if number >= first
    ]


def _find_start(target: etree._Element) -> etree._Element:
    """Return the element before which the text of an entry starts.

    A target at the beginning of a paragraph or heading stands for all of it.
    """
    for line in target.iterancestors(*_LINE_TAGS):
        if not _has_text_before(target, line):
            return line
    return target


def _has_text_before(target: etree._Element, ancestor: etree._Element) -> bool:
    for event, element in etree.iterwalk(ancestor, events=("start", "end")):
        if element is target:
            return False
        text = element.text if event == "start" else element.tail
        if text and text.strip():
            return True
    return False


def _divide(body: etree._Element, starts: set[etree._Element]) -> list[etree._Element]:
    """Copy `body` into one tree for what precedes the starts and one per start.

    A start can lie deep inside other elements. Each tree therefore gets its own
    copy of the elements that are open at its start.
    """
    # `originals` holds the open elements of `body`, outermost first, and `copies`
    # their copies in the last of `texts`. A start replaces all the copies.
    texts: list[etree._Element] = []
    originals: list[etree._Element] = []
    copies: list[etree._Element] = []

    def start_text() -> None:
        copies.clear()
        for original in originals:
            _open_copy(original, copies)
        texts.append(copies[0])

    def copy_children(original: etree._Element) -> None:
        originals.append(original)
        for child in original:
            if child in starts:
                start_text()
            _open_copy(child, copies)
            _append_text(copies[-1], child.text)
            copy_children(child)
            copies.pop()
            _append_text(copies[-1], child.tail)
        originals.pop()

    originals.append(body)
    start_text()
    originals.pop()
    copy_children(body)
    return texts


def _open_copy(original: etree._Element, copies: list[etree._Element]) -> None:
    """Add an empty copy of `original` inside the last of `copies`, and to the list."""
    if copies:
        copy = etree.SubElement(copies[-1], original.tag, dict(original.attrib))
    else:
        copy = etree.Element(original.tag, dict(original.attrib), original.nsmap)
    copies.append(copy)


def _append_text(element: etree._Element, text: str | None) -> None:
    """Add `text` after everything that `element` already holds."""
    if len(element):
        element[-1].tail = (element[-1].tail or "") + (text or "")
    else:
        element.text = (element.text or "") + (text or "")
