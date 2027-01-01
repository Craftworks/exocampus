"""Converts the text of chapter files to Markdown."""

import copy
import re
from collections.abc import Callable
from html import escape

from bs4 import BeautifulSoup, Tag
from bs4.element import PageElement
from lxml import etree
from markdownify import ATX, MarkdownConverter

from exocampus.source.chapters import ChapterFile
from exocampus.source.emphasis import Emphasis, mark_emphasis, write_emphasis
from exocampus.source.xhtml import (
    BLOCK_TAGS,
    LINE_TAGS,
    XHTML,
    has_block,
    wrap_inline_content,
)

_MATHML = "{http://www.w3.org/1998/Math/MathML}"

_EMPHASIS = {
    "b": Emphasis.STRONG,
    "strong": Emphasis.STRONG,
    "i": Emphasis.EMPHASIZED,
    "em": Emphasis.EMPHASIZED,
    "cite": Emphasis.EMPHASIZED,
    "dfn": Emphasis.EMPHASIZED,
    "var": Emphasis.EMPHASIZED,
    "s": Emphasis.STRUCK,
}
_CODE = ["code", "kbd", "samp", "tt"]
_MARKING = ["u", "ins", "mark"]
# Inline elements with a meaning that Markdown cannot express.
_HTML_ONLY = ["sup", "sub", "ruby", "math", *_MARKING]
# Follows inline code during the conversion. XML cannot contain this character.
_CODE_END = "\x07"
# Code that holds one of these cannot be Markdown, which would show them as text.
_NOT_IN_CODE = [*_HTML_ONLY, "s", "img"]
# Their tags say nothing, and would split the text.
_PLAIN = [XHTML + name for name in ("span", "font", "big", "small")]
# These serve the style and the links of the book, and would only be noise.
_OMITTED_ATTRIBUTES = {"class", "style", "id"}

_BLOCKS = {"hr", *(tag.removeprefix(XHTML) for tag in BLOCK_TAGS)}
_EMPTY = {"br", "img", "hr", "col", "wbr"}
# Where kept HTML gets a new line: before a block, and before the end of a container.
_HTML_LINE = re.compile(
    rf" *(</(?:table|thead|tbody|tfoot|tr|ul|ol|dl)>|<(?:{'|'.join(sorted(_BLOCKS))})[ >])"
)
_SPACE = re.compile(r"[ \t\r\n]+")
_LEADING_BLANKS = re.compile(r"\A(?:[ \t\r]*\n)+")
_LINE_GAP = re.compile(r"[ \t]*\n(?:[ \t]*\n)+")
_CELL_EDGES = re.compile(r"\A(?:\s|<br>)+|(?:\s|<br>)+\Z")
_SECTIONS = ["thead", "tbody", "tfoot"]


def convert_to_markdown(chapter_files: list[ChapterFile]) -> dict[str, str]:
    """Return the Markdown of each chapter file by file name, in the given order.

    The Markdown is CommonMark with the tables and the strikethrough of GitHub. It
    holds no text that the book does not contain. What Markdown cannot express stays
    as HTML without its classes, styles and identifiers:

    - superscripts, subscripts, ruby, formulas, underlined, inserted and highlighted
      text, definition lists, and lists with letters or with numbers of their own
    - a table with merged cells, or with a cell that does not fit on one line because
      it holds code, a list, another table or several paragraphs
    - code in which something is struck out or one of the above, or that holds an
      image, and inline code with line breaks

    Struck-out text is expected in `<s>`, as in `Book.body`.

    Other markup inside code, such as bold keywords, is left out. Links, images and
    footnotes get the default form of markdownify, which can lose their meaning.
    """
    # The default notation for a line break is two spaces. Keep it: a backslash at
    # the end of a paragraph would be read as text.
    converter = _Converter(heading_style=ATX, escape_misc=True)
    return {file.name: _convert(converter, file.text) for file in chapter_files}


def _convert(converter: MarkdownConverter, text: etree._Element) -> str:
    # The XML parser of BeautifulSoup shortens whitespace, except where told not to.
    soup = BeautifulSoup(
        etree.tostring(_simplify(text), encoding="unicode"),
        "xml",
        preserve_whitespace_tags={"pre"},
    )
    markdown = str(converter.convert_soup(soup))
    # The backticks of two pieces of code side by side would run together.
    markdown = markdown.replace(f"{_CODE_END}`", "<!-- -->`").replace(_CODE_END, "")
    return write_emphasis(markdown).strip("\n") + "\n"


def _simplify(text: etree._Element) -> etree._Element:
    """Return a copy with plainer markup, and names without a namespace.

    Inline elements hold no blocks, `<pre>` has its lines as text, and elements and
    attributes that say nothing are gone.
    """
    body = copy.deepcopy(text)
    etree.strip_elements(body, f"{XHTML}script", f"{XHTML}style", with_tail=False)
    # Inline Markdown cannot span blocks: "**# Title**" is no longer a heading.
    inline_names = [*_EMPHASIS, *_CODE, *_MARKING]
    for element in list(body.iter(*(XHTML + name for name in inline_names))):
        if has_block(element):
            wrap_inline_content(element, str(element.tag))
            element.tag = f"{XHTML}span"
    for link in body.iter(f"{XHTML}a"):
        if link.get("href") is None or has_block(link):
            link.tag = f"{XHTML}span"
    for code in body.iter(f"{XHTML}pre"):
        _write_code_lines(code)
    for line_break in body.iter(f"{XHTML}br"):
        # A line break in the file after it would end the paragraph.
        line_break.tail = (line_break.tail or "").lstrip(" \t\r\n")
    etree.strip_tags(body, *_PLAIN)
    for element in body.iter(f"{XHTML}*", f"{_MATHML}*"):
        element.tag = etree.QName(element).localname
        for name in list(element.attrib):
            if name in _OMITTED_ATTRIBUTES or str(name).startswith("{"):
                del element.attrib[name]
    etree.cleanup_namespaces(body)
    return body


def _write_code_lines(code: etree._Element) -> None:
    """Turn the elements that break lines into line breaks in the text.

    Blank lines at the start and space at the end are left out, except inside an
    element that is there.
    """
    last = ""
    is_line_over = False

    def add(text: str | None, *, starts_line: bool = False) -> str:
        """Return the text with the line break that is due before it."""
        nonlocal last, is_line_over
        text = text or ""
        if starts_line and last not in ("", "\n"):
            text = "\n" + text
        elif is_line_over and text and "\n" not in (last, text[0]):
            text = "\n" + text
        if text:
            is_line_over = False
            last = text[-1]
        return text

    lines = set()
    for event, element in list(etree.iterwalk(code, events=("start", "end"))):
        if element is code:
            if event == "start":
                code.text = _LEADING_BLANKS.sub("", add(code.text))
        elif event == "end":
            is_line_over = is_line_over or element in lines
            element.tail = add(element.tail)
        elif element.tag == f"{XHTML}br":
            element.tag = f"{XHTML}span"
            element.text = add("\n")
        elif element.tag in LINE_TAGS:
            element.tag = f"{XHTML}span"
            element.text = add(element.text, starts_line=True)
            lines.add(element)
        else:
            element.text = add(element.text)
    if len(code):
        code[-1].tail = (code[-1].tail or "").rstrip()
    else:
        code.text = (code.text or "").rstrip()


class _Converter(MarkdownConverter):
    """Converts what `_simplify` returns. The result holds marks for emphasis."""

    def process_tag(self, node: Tag, parent_tags: set[str] | None = None) -> str:
        """Convert an element. Those here are not made from converted children."""
        parents = parent_tags or set()
        if node.name == "table":
            return self._convert_table(node, parents)
        if node.name == "dl" or _has_special_numbers(node):
            return _write_html_block(node)
        if node.name == "pre":
            return _convert_code_block(node)
        if node.name in _CODE:
            return self._convert_inline_code(node, parents)
        if node.name in _HTML_ONLY:
            return self._write_inline_html(node)
        return str(super().process_tag(node, parents))  # type: ignore[misc]

    def _convert_emphasis(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        emphasis = _EMPHASIS[el.name]
        if any(_EMPHASIS.get(parent) is emphasis for parent in parent_tags):
            return text
        before, content, after = _split_edges(text)
        if not content:
            return text
        # Several line breaks in a row make a blank line, where emphasis would end.
        content = _LINE_GAP.sub(lambda gap: "<br>" * gap[0].count("\n"), content)
        return before + mark_emphasis(content, emphasis) + after

    convert_b = convert_strong = _convert_emphasis
    convert_i = convert_em = convert_cite = convert_dfn = convert_var = convert_b
    convert_s = convert_b

    def convert_a(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Keep the space at the edges, which the default can lose."""
        before, content, after = _split_edges(text)
        link = super().convert_a(el, content, parent_tags)  # type: ignore[misc]
        return f"{before}{link}{after}"

    def convert_q(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Leave out the quotation marks, which the book does not contain."""
        return text

    def convert_br(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Keep a line break in a table cell, which has to be one line of Markdown."""
        if not parent_tags.isdisjoint(("td", "th")):
            return "<br>"
        return str(super().convert_br(el, text, parent_tags))  # type: ignore[misc]

    def convert_img(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Keep the image in headings and table cells too."""
        parents = parent_tags - {"_inline"}
        return str(super().convert_img(el, text, parents))  # type: ignore[misc]

    def convert_td(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Return the content of a cell for one line of a Markdown table."""
        text = _SPACE.sub(" ", _CELL_EDGES.sub("", text))
        # Code and ordinary text already have a backslash before each pipe.
        return re.sub(r"(?<!\\)\|", r"\|", text)

    convert_th = convert_td

    def _convert_table(self, table: Tag, parents: set[str]) -> str:
        rows = []
        for part in table.find_all(["tr", *_SECTIONS], recursive=False):
            is_row = part.name == "tr"
            for row in [part] if is_row else part.find_all("tr", recursive=False):
                if cells := row.find_all(["td", "th"], recursive=False):
                    rows.append(cells)
        if not rows or not all(_fits_on_line(cell) for row in rows for cell in row):
            return _write_html_block(table)

        parents = parents | {"table"}
        lines = [[self.process_tag(cell, parents) for cell in row] for row in rows]
        head = rows[0][0].find_parent("thead")
        is_in_head = head is not None and head.parent is table
        if not (is_in_head or all(cell.name == "th" for cell in rows[0])):
            # A table of GitHub always has a header.
            lines.insert(0, [])
        # It also drops the cells that are beyond the header.
        width = max(map(len, lines))
        lines = [line + [""] * (width - len(line)) for line in lines]
        lines.insert(1, ["---"] * width)
        caption = "".join(
            self.process_tag(caption, parents)
            for caption in table.find_all("caption", recursive=False)
        )
        text = "\n".join(f"| {' | '.join(line)} |" for line in lines)
        return f"\n\n{caption}{text}\n\n"

    def _convert_inline_code(self, code: Tag, parents: set[str]) -> str:
        if code.find([*_NOT_IN_CODE, "br"]) is not None:
            return self._write_inline_html(code)
        before, text, after = _split_edges(_SPACE.sub(" ", code.get_text()))
        if not text:
            return before
        if not parents.isdisjoint(("td", "th")):
            text = text.replace("|", r"\|")
        fence = "`" * (_count_backticks(text) + 1)
        space = " " if "`" in text else ""
        return f"{before}{fence}{space}{text}{space}{fence}{_CODE_END}{after}"

    def _write_inline_html(self, element: Tag) -> str:
        """Return an element as HTML, in which Markdown still reads the text."""
        if not _has_content(element):
            return " " if element.get_text() else ""

        # A tag alone on a line would start a block, so there are no line breaks.
        def write_text(text: PageElement) -> str:
            line = _SPACE.sub(" ", str(text))
            return str(self.escape(line, set()))  # type: ignore[attr-defined]

        return _write_html(element, write_text)


def _has_special_numbers(element: Tag) -> bool:
    """Tell whether it is a list with letters, or numbers that do not just count up."""
    return element.name == "ol" and (
        element.get("type", "1") != "1"
        or element.get("reversed") is not None
        or any(
            item.get("value") is not None
            for item in element.find_all("li", recursive=False)
        )
    )


def _convert_code_block(code: Tag) -> str:
    if not _has_content(code):
        return ""
    if code.find(_NOT_IN_CODE) is not None:
        # Blank lines do not end this kind of HTML block.
        return f"\n\n{_write_html(code, _escape_html)}\n\n"
    text = _LEADING_BLANKS.sub("", code.get_text()).rstrip()
    fence = "`" * max(3, _count_backticks(text) + 1)
    return f"\n\n{fence}\n{text}\n{fence}\n\n"


def _write_html_block(element: Tag) -> str:
    """Return a block as HTML without blank lines, which would end it."""
    if not _has_content(element):
        return ""

    def write_text(text: PageElement) -> str:
        if text.find_parent("pre") is not None:
            return _escape_html(text).replace("\n", "&#10;")
        return _escape_html(_SPACE.sub(" ", str(text)))

    html = _HTML_LINE.sub(r"\n\1", _write_html(element, write_text))
    return f"\n\n{html.strip()}\n\n"


def _write_html(element: Tag, write_text: Callable[[PageElement], str]) -> str:
    """Return the element as HTML on one line, except for what `write_text` returns."""
    name = "code" if element.name == "tt" else element.name
    attributes = "".join(
        f' {key}="{escape(_SPACE.sub(" ", str(value)))}"'
        for key, value in element.attrs.items()
    )
    if name in _EMPTY:
        return f"<{name}{attributes}>"
    content = "".join(
        _write_html(child, write_text)
        if isinstance(child, Tag)
        else write_text(child)
        for child in element.children
    )
    return f"<{name}{attributes}>{content}</{name}>"


def _escape_html(text: object) -> str:
    return escape(str(text), quote=False)


def _has_content(element: Tag) -> bool:
    """Tell whether an element shows anything."""
    return bool(element.get_text().strip()) or element.find("img") is not None


def _find_blocks(element: Tag) -> list[Tag]:
    # Faster than a search for the names, which compares every element with each.
    return [child for child in element.find_all(True) if child.name in _BLOCKS]


def _fits_on_line(cell: Tag) -> bool:
    """Tell whether a table cell can be written in a Markdown table."""
    if any(cell.get(name, "1") != "1" for name in ("colspan", "rowspan")):
        return False
    blocks = _find_blocks(cell)
    if any(block.name not in ("p", "div") for block in blocks):
        return False
    paragraphs = [
        block
        for block in blocks
        if _has_content(block) and not any(map(_has_content, _find_blocks(block)))
    ]
    if not paragraphs:
        return True
    # Text or an image beside the only paragraph is another paragraph.
    return (
        len(paragraphs) == 1
        and paragraphs[0].get_text().strip() == cell.get_text().strip()
        and len(paragraphs[0].find_all("img")) == len(cell.find_all("img"))
    )


def _count_backticks(text: str) -> int:
    """Return the length of the longest run of backticks."""
    return max(map(len, re.findall("`+", text)), default=0)


def _split_edges(text: str) -> tuple[str, str, str]:
    """Return the space before the text, the text and the space after it."""
    content = text.strip()
    before, _, after = text.partition(content) if content else (text, "", "")
    return before, content, after
