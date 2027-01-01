"""Divides the text of a book into chapter files."""

from collections.abc import Iterable, Iterator, Set
from dataclasses import dataclass
from typing import NamedTuple

from lxml import etree

from exocampus.source.epub import Book, TocEntry
from exocampus.source.xhtml import BLOCK_TAGS, HEADING_TAGS, IMAGE_TAGS, XHTML

_PARAGRAPH_TAGS = [f"{XHTML}p", *HEADING_TAGS]
_TABLE = f"{XHTML}table"
_ROW = f"{XHTML}tr"
_SECTION_TAGS = [XHTML + name for name in ("caption", "thead", "tbody", "tfoot")]
_CELL_TAGS = [f"{XHTML}td", f"{XHTML}th"]


@dataclass(frozen=True)
class ChapterFile:
    """The content of one chapter file.

    `name` is the file name, such as `001.md`. `title` is the title of the
    table-of-contents entry that starts the file, which can be empty, or `None` for
    the text before the first entry. `text` is an XHTML `<body>` that shares nothing
    with the book it came from. Its elements are as in `Book.body`, with the same
    addresses. Where a file starts inside an element, it has a copy of that element
    with the same `id`.
    """

    name: str
    title: str | None
    text: etree._Element


def divide_book(book: Book, chapter_level: int) -> list[ChapterFile]:
    """Divide the text into one file per place that the entries point to.

    `chapter_level` is a level of the table of contents, where 1 is the outermost.
    Each entry at that level starts a file. An entry above it starts one only when
    it has text of its own, such as the introduction of a part. When it has only
    images, they open the next file, or close the last one when none follows.
    Entries below the level, and entries without a target, do not divide the text.

    The files are in reading order, and each runs to the start of the next one.
    Together they hold the whole text of the book. Text before the first of them
    is in `000.md`, which is left out when there is no such text.

    A table with a single cell, or with a heading in a cell, is there for layout: the
    table and its parts become `<div>` elements. In a book without any heading, a
    table in which an entry starts is one as well. The whole table decides, so the
    parts of a divided table are all treated alike.

    In a book without any heading, the first block with text of each entry, at
    whatever level, becomes a heading at the level of the entry. A block that
    begins before the entry stays as it is, and so do preformatted text and a table
    that is not for layout. An entry that has only images before the next entry gets
    no heading.
    """
    # Where entries share a start, the chapter comes first and then the outermost.
    entries = sorted(
        (
            (level, _find_start(target), title)
            for level, target, title in _list_targets(book.toc)
        ),
        key=lambda entry: (entry[0] != chapter_level, entry[0]),
    )
    levels: dict[etree._Element, int] = {}
    titles: dict[etree._Element, str] = {}
    for level, start, title in entries:
        levels.setdefault(start, level)
        titles.setdefault(start, title)

    headings = list(book.body.iter(*HEADING_TAGS))
    copies = _divide(
        book.body,
        {start for start, level in levels.items() if level <= chapter_level},
        _find_layout_parts(book.body, headings or levels),
    )
    if not headings:
        starts = {copies[start] for start in levels}
        for start, level in levels.items():
            _add_heading(copies[start], level, starts)

    texts: list[tuple[str, etree._Element]] = []
    images: list[etree._Element] = []
    for original, copy in copies.items():
        file_level = levels.get(original)
        if file_level is None or file_level > chapter_level:
            continue
        text = _get_root(copy)
        if file_level == chapter_level or _has_text(text):
            text[:0] = images
            images = []
            texts.append((titles[original], text))
        elif next(text.iter(*IMAGE_TAGS), None) is not None:
            images.extend(text)
    before = copies[book.body]
    (texts[-1][1] if texts else before).extend(images)

    files = [ChapterFile("000.md", None, before)] if _has_text(before) else []
    return files + [
        ChapterFile(f"{number:03}.md", title, text)
        for number, (title, text) in enumerate(texts, 1)
    ]


def _list_targets(
    toc: list[TocEntry], level: int = 1
) -> Iterator[tuple[int, etree._Element, str]]:
    """Yield the level, the target and the title of each entry that has a target."""
    for entry in toc:
        if entry.target is not None:
            yield level, entry.target, entry.title
        yield from _list_targets(entry.children, level + 1)


def _has_text(element: etree._Element) -> bool:
    return bool("".join(element.itertext()).strip())


def _find_start(target: etree._Element) -> etree._Element:
    """Return the element before which the text of an entry starts.

    A target at the beginning of a paragraph or heading stands for all of it.
    """
    for line in target.iterancestors(*_PARAGRAPH_TAGS):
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


def _find_layout_parts(
    body: etree._Element, headings: Iterable[etree._Element]
) -> set[etree._Element]:
    """Return the tables that are there for layout, and their rows, cells and so on.

    `headings` holds the headings, or the elements that are going to be headings.
    """
    tables = set()
    for heading in headings:
        is_in_row = False
        for element in [heading, *heading.iterancestors()]:
            if element.tag in (_ROW, *_CELL_TAGS):
                is_in_row = True
            elif element.tag == _TABLE:
                if is_in_row:
                    tables.add(element)
                is_in_row = False
    parts: set[etree._Element] = set()
    for table in body.iter(_TABLE):
        # Not `iter`, which would also find the cells of a table inside this one.
        sections = [table, *table.iterchildren(*_SECTION_TAGS)]
        rows = [row for section in sections for row in section.iterchildren(_ROW)]
        cells = [cell for row in rows for cell in row.iterchildren(*_CELL_TAGS)]
        if table in tables or len(cells) <= 1:
            parts.update(sections, rows, cells)
    return parts


def _divide(
    body: etree._Element,
    starts: Set[etree._Element],
    layout_parts: Set[etree._Element],
) -> dict[etree._Element, etree._Element]:
    """Copy `body` into one tree for what precedes the starts and one per start.

    Return the copy of each element, in reading order. The copy of `body` is the
    root of the first tree, and the copy of a start is in the tree of that start.

    A start can lie deep inside other elements. Each tree therefore gets its own
    copy of the elements that are open at its start. For an element that is copied
    several times, the first copy is returned. The copies of `layout_parts` are
    `<div>` elements.
    """
    copies: dict[etree._Element, etree._Element] = {}
    # `originals` holds the open elements of `body`, outermost first, and `opened`
    # their copies in the current tree. A start replaces all of `opened`.
    originals: list[etree._Element] = []
    opened: list[etree._Element] = []

    def open_copy(original: etree._Element) -> None:
        _open_copy(original, opened)
        if original in layout_parts:
            opened[-1].tag = f"{XHTML}div"

    def copy_element(original: etree._Element) -> None:
        if original in starts:
            opened.clear()
            for ancestor in originals:
                open_copy(ancestor)
        open_copy(original)
        copies[original] = opened[-1]
        _append_text(opened[-1], original.text)
        originals.append(original)
        for child in original:
            copy_element(child)
            opened.pop()
            _append_text(opened[-1], child.tail)
        originals.pop()

    copy_element(body)
    return copies


def _get_root(element: etree._Element) -> etree._Element:
    return element.getroottree().getroot()


def _add_heading(
    start: etree._Element, level: int, starts: Set[etree._Element]
) -> None:
    """Make the first block with text of the entry at `start` a heading.

    `starts` holds the starts of all entries. The block stays as it is when it
    begins before the entry, is preformatted or in a table, or is a heading already.
    """
    found = _find_text(start, starts)
    if found is None:
        return
    # A line is an unbroken run of inline content: the children of `block` from
    # `first` to `end`, and the text before them.
    block = found.element
    first = 0
    if found.is_tail:
        block, first = _get_position(block)
        first += 1
    while block.tag not in BLOCK_TAGS:
        block, first = _get_position(block)
    end = first
    while first > 0 and block[first - 1].tag not in BLOCK_TAGS:
        first -= 1
    while end < len(block) and block[end].tag not in BLOCK_TAGS:
        end += 1

    # The line begins before the entry when its own first text is another one.
    leading = (
        _TextPlace(block[first - 1], True) if first > 0 else _TextPlace(block, False)
    )
    if (leading if leading.is_visible() else _find_text(block[first])) != found:
        return

    if block.tag == _TABLE or next(block.iterancestors(_TABLE), None) is not None:
        return
    tag = HEADING_TAGS[min(level, len(HEADING_TAGS)) - 1]
    if block.tag == f"{XHTML}p":
        block.tag = tag
    elif block.tag not in (f"{XHTML}pre", *HEADING_TAGS):
        # Other blocks have a meaning of their own, or hold further blocks.
        heading = block.makeelement(tag, nsmap=block.nsmap)
        if first > 0:
            heading.text, block[first - 1].tail = block[first - 1].tail, None
        else:
            heading.text, block.text = block.text, None
        heading.extend(block[first:end])
        block.insert(first, heading)


class _TextPlace(NamedTuple):
    """A place that holds text: the `tail` of `element`, or else its `text`."""

    element: etree._Element
    is_tail: bool

    def is_visible(self) -> bool:
        text = self.element.tail if self.is_tail else self.element.text
        return bool((text or "").strip())


def _find_text(
    start: etree._Element, starts: Set[etree._Element] = frozenset()
) -> _TextPlace | None:
    """Return the first place with visible text, from `start` to the end of its tree.

    Once it has passed an image, the search ends at the next of `starts`: the
    image is then all that the entry has. Without an image, entries share the text.
    It reads no further than needed, because a book can have many entries.
    """
    has_image = False
    node = start
    while True:
        for event, element in etree.iterwalk(node, events=("start", "end")):
            if event == "start":
                if has_image and element in starts:
                    return None
                has_image = has_image or element.tag in IMAGE_TAGS
            place = _TextPlace(element, event == "end")
            if place.is_visible():
                return place
        while (following := node.getnext()) is None:
            parent = node.getparent()
            if parent is None:
                return None
            node = parent
            place = _TextPlace(node, True)
            if place.is_visible():
                return place
        node = following


def _get_position(element: etree._Element) -> tuple[etree._Element, int]:
    """Return the parent of `element`, which is not a root, and the index in it."""
    parent = element.getparent()
    assert parent is not None
    return parent, parent.index(element)


def _open_copy(original: etree._Element, copies: list[etree._Element]) -> None:
    """Add an empty copy of `original` inside the last of `copies`, and to the list."""
    if copies:
        copy = etree.SubElement(copies[-1], original.tag, dict(original.attrib))
    else:
        copy = etree.Element(original.tag, dict(original.attrib), original.nsmap)
    copies.append(copy)


def _append_text(element: etree._Element, text: str | None) -> None:
    """Add `text` after everything that `element` already holds."""
    # Not `len(element)`, which counts all the children on every call.
    last = next(element.iterchildren(reversed=True), None)
    if last is not None:
        last.tail = (last.tail or "") + (text or "")
    else:
        element.text = (element.text or "") + (text or "")
