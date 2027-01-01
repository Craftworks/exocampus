"""Compares the text of a book with the Markdown made from it."""

import codecs
import re
from collections.abc import Iterable, Set
from dataclasses import dataclass
from enum import Enum, auto
from html.entities import html5
from html.parser import HTMLParser
from itertools import islice, takewhile
from urllib.parse import urlsplit
from xml.etree import ElementTree
from xml.parsers import expat

from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.footnote import footnote_plugin

from exocampus.source.epub import EPUB_TYPE, Book
from exocampus.source.xhtml import LINE_TAGS, XHTML

# Their content is not text that a reader sees.
_HIDDEN_TAGS = {f"{XHTML}script", f"{XHTML}style"}

# Values of `epub:type` and `role`.
_NOTE_REFERENCES = {"noteref", "doc-noteref"}
_BACK_LINKS = {"backlink", "doc-backlink"}
_NOTES = set(
    "footnote footnotes endnote endnotes rearnote rearnotes "
    "doc-footnote doc-endnote doc-endnotes".split()
)
# Such as "1", "[1]", "1, 2", "*", "a", "iv", "注1", "Note 1" and the arrow of a back
# link. Some books open a note from a word of the sentence, which has to be kept.
_NOTE_NUMBER = re.compile(
    r"\W*(note|[訳原脚]?[注註])?"
    r"[\W\d⁰¹²³⁴-⁹①-⑳]*"
    r"([a-z]|(xl|l?x{0,3})(ix|iv|v?i{0,3}))?\W*",
    re.IGNORECASE,
)

# How many characters an error shows before and after the first difference.
_CONTEXT = 50


@dataclass(frozen=True)
class TextPlace:
    """A place in a text, for showing it to the curator.

    `file` is the path in the EPUB or the name of the Markdown file, and `text` the
    text around the place, on one line. A place after the end of the text is in the
    last file. `file` is empty when there is no file at all.
    """

    file: str
    text: str


@dataclass(frozen=True)
class TextDifference:
    """The first place where the Markdown does not hold the text of the book."""

    epub: TextPlace
    markdown: TextPlace


def find_text_difference(
    book: Book, markdown_files: dict[str, str]
) -> TextDifference | None:
    """Return the first difference between the two texts, or `None`.

    `markdown_files` maps file names to Markdown in reading order. All files together
    are compared with the whole book, so text that no file holds is found as well. The
    text of the book comes from `Book.text_files`, not from `Book.body`, so text lost
    while reading the EPUB is found too.

    Whitespace and markup do not count, except that the lines and the indentation of
    preformatted code have to be the same. Footnote numbers and back links can be
    missing from the Markdown, where the book marks them with `epub:type` or `role`,
    or links a number or sign to a place in the book inside a note that it marks. A
    number that is ordinary text at the start of a note has to stay. Alternative text
    of images is not compared, and characters are compared as they are, without Unicode
    normalization.
    """
    epub = _read_epub_text(book)
    markdown = _read_markdown_text(markdown_files)
    positions = _find_mismatch(epub, "".join(piece.compared for piece in markdown))
    if positions is None:
        return None
    return TextDifference(
        _show_place(epub, positions[0]), _show_place(markdown, positions[1])
    )


@dataclass(frozen=True)
class _Piece:
    """A run of text in one file.

    `shown` is the text as an error shows it, and `compared` the part of it that
    counts. An optional piece can be missing from the other side.
    """

    file: str
    shown: str
    compared: str
    is_optional: bool


class _Kind(Enum):
    TEXT = auto()
    CODE = auto()
    OPTIONAL_TEXT = auto()


@dataclass(frozen=True)
class _Run:
    """The parts of a piece that is not complete yet."""

    file: str
    kind: _Kind
    parts: list[str]


class _TextCollector:
    """Joins the small parts in which a parser reports text into pieces."""

    def __init__(self) -> None:
        self._file = ""
        self._runs: list[_Run] = []
        self._is_line_over = False

    def start_file(self, name: str) -> None:
        """Take the text from here on as ordinary text of the file `name`."""
        self._file = name
        self.start(_Kind.TEXT)

    def start(self, kind: _Kind) -> None:
        """Begin a new piece, to which all text from here on belongs."""
        self._runs.append(_Run(self._file, kind, []))
        self._is_line_over = False

    @property
    def kind(self) -> _Kind:
        """The kind of the piece to which text is now added."""
        return self._runs[-1].kind

    def add(self, text: str) -> None:
        """Add text. A file has been started before."""
        if not text:
            return
        if self._is_line_over and not text.startswith("\n"):
            self.break_line()
        self._is_line_over = False
        self._runs[-1].parts.append(text)

    def break_line(self) -> None:
        """Start a new line, unless the text of the piece is at the start of one."""
        parts = self._runs[-1].parts
        if parts and not parts[-1].endswith("\n"):
            parts.append("\n")

    def end_line(self) -> None:
        """Start a new line before the next text, unless that begins with one."""
        self._is_line_over = True

    def get_pieces(self) -> list[_Piece]:
        """Return all text added so far, in order."""
        pieces = []
        for run in self._runs:
            text = "".join(run.parts)
            if run.kind is _Kind.CODE:
                shown = compared = _normalize_code(text)
            else:
                shown = re.sub(r"\s+", " ", text)
                compared = shown.replace(" ", "")
            is_optional = run.kind is _Kind.OPTIONAL_TEXT
            pieces.append(_Piece(run.file, shown, compared, is_optional))
        return pieces


def _normalize_code(code: str) -> str:
    """Remove what is invisible: space at the ends of lines, blank lines around them.

    The code keeps a line break at each end, so that it never equals ordinary text.
    """
    lines = "\n".join(line.rstrip() for line in code.split("\n")).strip("\n")
    return f"\n{lines}\n" if lines else ""


def _read_epub_text(book: Book) -> list[_Piece]:
    collector = _TextCollector()
    for file in book.text_files:
        collector.start_file(file.name)
        body = _parse_xhtml(file.content).find(f"{XHTML}body")
        assert body is not None, "read_epub refuses a file without a body"
        _collect_element(body, collector)
    return collector.get_pieces()


def _collect_element(
    element: ElementTree.Element, collector: _TextCollector, is_in_note: bool = False
) -> None:
    if element.tag in _HIDDEN_TAGS:
        return
    types = set(f"{element.get(EPUB_TYPE, '')} {element.get('role', '')}".split())
    is_in_note = is_in_note or not types.isdisjoint(_NOTES)
    kind = _Kind.TEXT
    # Code is one piece, whatever is inside it: Markdown has no footnotes there.
    if collector.kind is _Kind.TEXT:
        if element.tag == f"{XHTML}pre":
            kind = _Kind.CODE
        elif _is_note_link(element, types, is_in_note):
            kind = _Kind.OPTIONAL_TEXT
    if kind is not _Kind.TEXT:
        collector.start(kind)
    elif collector.kind is _Kind.CODE and element.tag in LINE_TAGS:
        collector.break_line()
    collector.add(element.text or "")
    for child in element:
        _collect_element(child, collector, is_in_note)
        if collector.kind is _Kind.CODE and child.tag in LINE_TAGS:
            collector.end_line()
        collector.add(child.tail or "")
    if kind is not _Kind.TEXT:
        collector.start(_Kind.TEXT)
    elif element.tag == f"{XHTML}br":
        collector.add("\n")
    elif element.tag in LINE_TAGS and collector.kind is not _Kind.CODE:
        # Keeps the text of an error readable.
        collector.add(" ")


def _is_note_link(
    element: ElementTree.Element, types: Set[str], is_in_note: bool
) -> bool:
    """Tell whether the element is the number of a footnote or a link back to it."""
    if not types.isdisjoint(_BACK_LINKS):
        return True
    href = element.get("href", "")
    is_link_to_place = "#" in href and not urlsplit(href).scheme
    if types.isdisjoint(_NOTE_REFERENCES) and not (is_in_note and is_link_to_place):
        return False
    return _NOTE_NUMBER.fullmatch("".join(element.itertext())) is not None


_XML_DECLARATION = re.compile(r"\s*<\?xml\s.*?\?>", re.DOTALL)
_ENCODING = re.compile(rb"""<\?xml\s[^>]*?encoding\s*=\s*["']([\w.:-]+)""")


def _parse_xhtml(content: bytes) -> ElementTree.Element:
    """Parse a file that `read_epub` accepted, with another parser than it uses.

    With the same parser, text that the parser loses would be missing on both sides
    of the comparison.
    """
    if content.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    elif declared := _ENCODING.match(content):
        encoding = declared[1].decode("ascii")
    else:
        encoding = "utf-8"
    text = content.decode(encoding).removeprefix("\ufeff")

    builder = ElementTree.TreeBuilder()
    parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.StartElementHandler = lambda name, attributes: builder.start(
        _format_name(name),
        {_format_name(key): value for key, value in attributes.items()},
    )
    parser.EndElementHandler = lambda name: builder.end(_format_name(name))
    parser.CharacterDataHandler = builder.data
    # Expat reports an entity that it does not know, such as &nbsp;, only when a DTD
    # that it has not read could define it. Otherwise it stops there.
    parser.UseForeignDTD(True)
    parser.SkippedEntityHandler = lambda name, is_parameter_entity: builder.data(
        "" if is_parameter_entity else html5[f"{name};"]
    )
    # The declaration can state an encoding, which decoding has made wrong, and
    # standalone="yes", which makes unknown entities errors again.
    parser.Parse(_XML_DECLARATION.sub("", text, count=1), True)
    return builder.close()


def _format_name(name: str) -> str:
    """Write the name of an element or attribute as ElementTree does."""
    return f"{{{name}" if "}" in name else name


def _read_markdown_text(markdown_files: dict[str, str]) -> list[_Piece]:
    parser = _create_markdown_parser()
    collector = _TextCollector()
    for name, markdown in markdown_files.items():
        collector.start_file(name)
        _collect_tokens(parser.parse(markdown), collector)
    return collector.get_pieces()


def _create_markdown_parser() -> MarkdownIt:
    parser = MarkdownIt("js-default", {"html": True})
    # The defaults change the visible text of a link to a URL, and leave a link that
    # could be unsafe on a website as text.
    parser.normalizeLinkText = lambda link: link  # type: ignore[method-assign]
    parser.validateLink = lambda url: True  # type: ignore[method-assign]
    parser.use(footnote_plugin)
    # Leave footnotes where they are, and read "^[" as the text that it is on GitHub.
    parser.disable(["footnote_tail", "footnote_inline"])
    return parser


def _collect_tokens(tokens: Iterable[Token], collector: _TextCollector) -> None:
    for token in tokens:
        if token.type == "inline":
            _collect_tokens(token.children or [], collector)
            collector.add(" ")
        elif token.type in ("fence", "code_block"):
            collector.start(_Kind.CODE)
            collector.add(token.content)
            collector.start(_Kind.TEXT)
        elif token.type in ("html_block", "html_inline"):
            html = _HtmlReader(collector)
            html.feed(token.content)
            html.close()
        elif token.type in ("softbreak", "hardbreak"):
            collector.add("\n")
        elif token.type != "image":
            collector.add(token.content)


class _HtmlReader(HTMLParser):
    """Passes the text of a piece of HTML, which can lack end tags, to a collector."""

    def __init__(self, collector: _TextCollector) -> None:
        super().__init__()
        self._collector = collector

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "pre":
            self._collector.start(_Kind.CODE)
        elif tag == "br":
            self._collector.add("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "pre":
            self._collector.start(_Kind.TEXT)

    def handle_data(self, data: str) -> None:
        self._collector.add(data)


def _find_mismatch(epub: list[_Piece], markdown: str) -> tuple[int, int] | None:
    """Return the position of the first mismatch in the book and in `markdown`.

    Both count compared characters. Return `None` when `markdown` holds all pieces.
    """
    # An optional piece leaves two places where the next one can start. Trying only
    # one of them fails when the text after a footnote number begins with a digit.
    starts = {0}
    position = 0
    for piece in epub:
        text = piece.compared
        ends = {
            start + len(text) for start in starts if markdown.startswith(text, start)
        }
        if piece.is_optional:
            ends |= starts
        if not ends:
            equal, start = max(
                (_count_equal(text, markdown, start), start) for start in starts
            )
            return position + equal, start + equal
        starts = ends
        position += len(text)
    return None if len(markdown) in starts else (position, max(starts))


def _count_equal(text: str, markdown: str, start: int) -> int:
    """Return how many characters of `text` are in `markdown` from `start` on."""
    rest = islice(markdown, start, None)
    pairs = zip(text, rest, strict=False)
    return sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], pairs))


def _show_place(pieces: list[_Piece], position: int) -> TextPlace:
    """Return the place that has `position` compared characters before it."""
    file = ""
    shown = ""
    place = None
    for piece in pieces:
        if place is None:
            file = piece.file
            if position < len(piece.compared):
                place = len(shown) + _find_shown(piece, position)
            position -= len(piece.compared)
        shown += piece.shown
    if place is None:
        place = len(shown)
    around = shown[max(place - _CONTEXT, 0) : place + _CONTEXT].strip()
    return TextPlace(file, around.replace("\n", r"\n").replace("\t", r"\t"))


def _find_shown(piece: _Piece, position: int) -> int:
    """Return the index in `piece.shown` of a character of `piece.compared`."""
    if piece.shown == piece.compared:
        return position
    indexes = (index for index, char in enumerate(piece.shown) if char != " ")
    return next(islice(indexes, position, None))
