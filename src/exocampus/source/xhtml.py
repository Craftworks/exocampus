"""What the modules that work on the XHTML of a book share."""

import posixpath
import re
from urllib.parse import quote, unquote

from lxml import etree

XHTML = "{http://www.w3.org/1999/xhtml}"
SVG = "{http://www.w3.org/2000/svg}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"

HEADING_TAGS = [f"{XHTML}h{level}" for level in range(1, 7)]
BLOCK_TAGS = {
    *HEADING_TAGS,
    *(
        XHTML + name
        for name in (
            "address article aside blockquote body caption center dd details div dl dt "
            "fieldset figcaption figure footer form header hgroup hr li main nav ol p "
            "pre section summary table tbody td tfoot th thead tr ul"
        ).split()
    ),
}
# The same names without the namespace.
BLOCK_NAMES = {tag.removeprefix(XHTML) for tag in BLOCK_TAGS}
IMAGE_TAGS = {f"{XHTML}img", f"{SVG}svg"}
# The blocks that start and end a line of preformatted code.
LINE_TAGS = {*HEADING_TAGS, *(XHTML + name for name in "dd div dt li p td th".split())}

# The start of a link that leaves the book: a scheme, or a host without one.
_OUTSIDE = re.compile(r"[a-z][a-z0-9+.-]*:|//", re.IGNORECASE)
# What has a meaning in an address, or would end it.
_RESERVED_IN_ADDRESS = re.compile(r"[\s\x00-\x1f%#?:]")


def is_link_in_book(href: str) -> bool:
    """Tell whether a link, as written in the book or as an address, stays in it."""
    return _OUTSIDE.match(href.strip()) is None


def write_address(name: str, fragment: str = "") -> str:
    """Return the address of a file in the EPUB, or of a place in it.

    An address is a URL relative to the root of the EPUB, such as
    `OEBPS/a%20b.xhtml#n1`. One place has one spelling, which holds no whitespace, so
    addresses can be compared as text.
    """
    parts = [name, fragment] if fragment else [name]
    return "#".join(percent_encode(part, _RESERVED_IN_ADDRESS) for part in parts)


def percent_encode(text: str, characters: re.Pattern[str]) -> str:
    """Write the characters of `text` that the pattern matches as in a URL."""
    return characters.sub(lambda match: quote(match[0], safe=""), text)


def resolve_link(base: str, href: str) -> tuple[str, str]:
    """Return the file name and the fragment of a link in the file `base`.

    Both file names are paths in the EPUB.
    """
    # Decoding first would take an encoded "#" for the start of the fragment.
    path, _, fragment = href.partition("#")
    folder = posixpath.dirname(base)
    name = posixpath.normpath(posixpath.join(folder, unquote(path))) if path else base
    return name, unquote(fragment)


def has_block(element: etree._Element) -> bool:
    """Tell whether a block is inside the element, at any depth."""
    # Most inline elements hold only text, and a search for so many names is slow.
    if len(element) == 0:
        return False
    return next(element.iterdescendants(*BLOCK_TAGS), None) is not None


def wrap_inline_content(element: etree._Element, tag: str) -> None:
    """Put all text inside the element into new elements with the name `tag`.

    Where the element holds blocks, each run of inline content gets a new element
    inside the innermost block, so that the new elements never hold a block.
    Existing elements stay in the tree. A run without visible text gets no element.
    """
    children = list(element)
    run = element.makeelement(tag, nsmap=element.nsmap)
    run.text, element.text = element.text, None
    element.insert(0, run)
    runs = [run]
    for child in children:
        if child.tag in BLOCK_TAGS or has_block(child):
            run = element.makeelement(tag, nsmap=element.nsmap)
            run.text, child.tail = child.tail, None
            child.addnext(run)
            runs.append(run)
            wrap_inline_content(child, tag)
        else:
            run.append(child)
    for run in runs:
        if not "".join(run.itertext()).strip():
            _unwrap(run)


def _unwrap(element: etree._Element) -> None:
    """Replace an element that has no tail with its content."""
    parent = element.getparent()
    assert parent is not None
    previous = element.getprevious()
    if previous is not None:
        previous.tail = (previous.tail or "") + (element.text or "")
    else:
        parent.text = (parent.text or "") + (element.text or "")
    for child in list(element):
        element.addprevious(child)
    parent.remove(element)
