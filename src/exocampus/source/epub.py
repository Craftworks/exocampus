"""Reads an EPUB into a form that does not depend on how EPUBs are packaged."""

import codecs
import copy
import io
import itertools
import re
import zipfile
import zlib
from collections.abc import Iterator, Set
from dataclasses import dataclass, replace
from html.entities import html5
from pathlib import Path

from lxml import etree

from exocampus.errors import CuratorError
from exocampus.source.book_title import BookTitle, divide_title
from exocampus.source.strikethrough import StrikethroughReader
from exocampus.source.xhtml import (
    XHTML,
    XLINK_HREF,
    is_link_in_book,
    resolve_link,
    write_address,
)

EPUB_TYPE = "{http://www.idpf.org/2007/ops}type"
_CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
_PACKAGE = "{http://www.idpf.org/2007/opf}"
_DUBLIN_CORE = "{http://purl.org/dc/elements/1.1/}"
_NCX = "{http://www.daisy.org/z3986/2005/ncx/}"
_CIPHER_REFERENCE = "{http://www.w3.org/2001/04/xmlenc#}CipherReference"
_LINK_ATTRIBUTES = ("href", "src", XLINK_HREF)


@dataclass(frozen=True)
class TocEntry:
    """One table-of-contents entry.

    `target` is the element of `Book.body` that the entry points to, or `None` when
    the entry has no link, or holds other entries and links to a missing file.
    """

    title: str
    target: etree._Element | None
    children: list[TocEntry]


@dataclass(frozen=True)
class TextFile:
    """One XHTML file as the EPUB holds it: its path in the EPUB and its bytes."""

    name: str
    content: bytes


@dataclass(frozen=True)
class Book:
    """The content of an EPUB.

    `epub` is the EPUB file itself, byte for byte. `title` is the first title that
    the EPUB states. `isbn` is the first ISBN in its metadata, without hyphens, and
    empty when there is none. `language` is the first language that the EPUB states,
    as it is written there. `toc` holds the outermost entries, and at least one entry
    in it has a target. `body` is one XHTML `<body>` with the text in reading order:
    each child is a `<div>` with the content of one file. It holds no comments or
    processing instructions. Text that the book strikes out, by a tag or in CSS, is
    inside `<s>`, which holds no blocks; no other tag strikes text out. Its links, in
    `href`, `src` and `xlink:href`, are addresses as `write_address` returns them,
    except those that leave the book. The `id` of an element holds all addresses that
    lead to it, separated by spaces, so the target of a link has that address in its
    `id`. Where the book gives several elements the same address, it means the first.
    `text_files` holds the files that `body` was read from, in the same order, for
    checking that reading them lost no text. `warnings` holds a sentence or more for
    the curator about each flaw that did not prevent reading the book, such as an
    entry left out of `toc` because its file is missing.
    """

    epub: bytes
    title: BookTitle
    isbn: str
    language: str
    toc: list[TocEntry]
    body: etree._Element
    text_files: list[TextFile]
    warnings: list[str]

    @property
    def toc_level_sizes(self) -> list[int]:
        """The number of entries at each level of the table of contents.

        The outermost level comes first. There is at least one level.
        """
        sizes = []
        entries = self.toc
        while entries:
            sizes.append(len(entries))
            entries = [child for entry in entries for child in entry.children]
        return sizes


def read_epub(path: Path) -> Book:
    """Read the EPUB at `path`, whatever its size.

    Raises `CuratorError` when the file cannot be read as an EPUB, or lacks
    something that a `Book` needs.
    """
    try:
        data = path.read_bytes()
    except OSError as error:
        raise CuratorError(
            f"The EPUB cannot be read: {error}\nCheck the path."
        ) from error
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise CuratorError(
            f"{path} is not an EPUB: {error}\nGive the path of an EPUB file."
        ) from error
    with archive:
        files = _Archive(path, archive)
        encrypted = _list_encrypted_files(files)
        return _read_book(replace(files, encrypted=encrypted), data)


@dataclass(frozen=True)
class _Archive:
    """The files inside an EPUB.

    `encrypted` holds the names of the files that the EPUB declares as encrypted.
    Reading one of them is an error. The tool never reads fonts or images, so a book
    in which only the fonts are obfuscated, which is declared in the same way, can be
    read.
    """

    path: Path
    archive: zipfile.ZipFile
    encrypted: Set[str] = frozenset()

    def parse(self, name: str) -> etree._Element:
        """Return the root element of the XML file `name`."""
        return self.parse_content(TextFile(name, self.read(name)))

    def read(self, name: str) -> bytes:
        """Return the content of the file `name`."""
        if name in self.encrypted:
            raise self.error(
                f"it has DRM, because {name} is encrypted",
                "Use a copy of the book without DRM.",
            )
        try:
            return self.archive.read(name)
        except KeyError as error:
            raise self.error(f"it has no file {name}") from error
        # zipfile raises RuntimeError for a file with a password.
        except (zipfile.BadZipFile, zlib.error, RuntimeError) as error:
            raise self.error(f"{name} cannot be unpacked: {error}") from error

    def read_if_present(self, name: str) -> bytes | None:
        """Return the content of the file `name`, or `None` when there is none."""
        return self.read(name) if self.has(name) else None

    def has(self, name: str) -> bool:
        """Tell whether the EPUB has a file `name`."""
        return name in self.archive.NameToInfo

    def parse_content(self, file: TextFile) -> etree._Element:
        """Return the root element of an XML file that is already read."""
        try:
            return _parse_xml(file.content)
        except (etree.XMLSyntaxError, UnicodeDecodeError) as error:
            raise self.error(f"{file.name} is not valid XML: {error}") from error

    def error(
        self,
        reason: str,
        advice: str = "Use another copy of the book, or correct the EPUB.",
    ) -> CuratorError:
        """Return the error for an EPUB that cannot be used because of `reason`."""
        return CuratorError(f"{self.path} cannot be added: {reason}.\n{advice}")


# In CDATA and comments, an ampersand is an ordinary character.
_ENTITY = re.compile(rb"<!\[CDATA\[.*?\]\]>|<!--.*?-->|&(\w+;)", re.DOTALL)
_XML_ENTITIES = {"amp;", "lt;", "gt;", "quot;", "apos;"}


def _parse_xml(data: bytes) -> etree._Element:
    encoding = None
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        data = data.decode("utf-16").encode("utf-8")
        encoding = "utf-8"
    parser = etree.XMLParser(
        encoding=encoding, no_network=True, remove_comments=True, remove_pis=True
    )
    return etree.fromstring(_ENTITY.sub(_replace_named_entity, data), parser)


def _replace_named_entity(match: re.Match[bytes]) -> bytes:
    """XHTML allows the named entities of HTML, but the XML parser stops at them."""
    name = (match[1] or b"").decode("ascii", "replace")
    if name in _XML_ENTITIES or name not in html5:
        return match[0]
    return "".join(f"&#{ord(character)};" for character in html5[name]).encode("ascii")


def _list_encrypted_files(archive: _Archive) -> set[str]:
    """Return the names of the files that the EPUB declares as encrypted."""
    name = "META-INF/encryption.xml"
    content = archive.read_if_present(name)
    if content is None:
        return set()
    declaration = archive.parse_content(TextFile(name, content))
    # Unlike other links in an EPUB, these start at its root.
    return {
        resolve_link("", reference.get("URI", ""))[0]
        for reference in declaration.iter(_CIPHER_REFERENCE)
    }


def _read_book(archive: _Archive, epub: bytes) -> Book:
    rootfile = archive.parse("META-INF/container.xml").find(f".//{_CONTAINER}rootfile")
    package_name = rootfile.get("full-path") if rootfile is not None else None
    if package_name is None:
        raise archive.error("META-INF/container.xml names no package document")
    package = archive.parse(package_name)

    languages = package.iterfind(f".//{_DUBLIN_CORE}language")
    stated = (text for item in languages if (text := (item.text or "").strip()))
    language = next(stated, None)
    if language is None:
        raise archive.error("it does not state its language")

    title = _read_title(package.find(f".//{_DUBLIN_CORE}title"))

    items = {
        item.get("id"): item for item in package.iterfind(f".//{_PACKAGE}item")
    }
    names = {
        item_id: resolve_link(package_name, item.get("href", ""))[0]
        for item_id, item in items.items()
    }

    body = etree.Element(f"{XHTML}body", nsmap={None: XHTML[1:-1]})
    text_files: list[TextFile] = []
    # By address, in reading order.
    targets: dict[str, etree._Element] = {}
    strikethrough = StrikethroughReader(archive.read_if_present)
    for itemref in package.iterfind(f".//{_PACKAGE}itemref"):
        item_id = itemref.get("idref")
        if item_id not in names:
            raise archive.error(f"its reading order names an unknown item {item_id}")
        name = names[item_id]
        file = TextFile(name, archive.read(name))
        text_files.append(file)
        root = archive.parse_content(file)
        document = root.find(f"{XHTML}body")
        if document is None:
            raise archive.error(f"{name} is in the reading order but has no text")
        strikethrough.mark(root, name)
        # A copy declares its namespaces itself. Without the declaration on <html>,
        # lxml needs quadratic time to move the original into another tree.
        document = copy.deepcopy(document)
        document.tag = f"{XHTML}div"
        body.append(document)
        for element in document.iter():
            anchors = []
            if element is document:
                # A file is a place too, without a fragment.
                anchors.append("")
                if anchor := root.get("id", ""):
                    anchors.append(anchor)
            if anchor := element.attrib.pop("id", ""):
                anchors.append(anchor)
            if element.tag == f"{XHTML}a" and (
                anchor := element.attrib.pop("name", "")
            ):
                anchors.append(anchor)
            addresses = [write_address(name, anchor) for anchor in anchors]
            for address in addresses:
                targets.setdefault(address, element)
            if addresses:
                element.set("id", " ".join(addresses))
            for attribute in _LINK_ATTRIBUTES:
                link = element.get(attribute)
                if link is not None and is_link_in_book(link):
                    element.set(attribute, write_address(*resolve_link(name, link)))

    # A book with both kinds has the NCX only for readers without EPUB 3.
    tocs = [
        (names[item_id], _read_nav)
        for item_id, item in items.items()
        if "nav" in item.get("properties", "").split()
    ] + [
        (names[item_id], _read_ncx)
        for item_id, item in items.items()
        if item.get("media-type") == "application/x-dtbncx+xml"
    ]
    unused: list[str] = []
    for name, read_links in tocs:
        links = read_links(archive.parse(name))
        warnings: list[str] = []
        toc = _locate_entries(archive, name, links, targets, warnings)
        places = list(_list_places(toc))
        if not places:
            unused.append(
                f"The table of contents in {name} is not used, because none of its "
                "entries points to the text."
            )
        else:
            order_flaw = _find_order_flaw(places, targets)
            if order_flaw is not None:
                warnings.append(order_flaw)
            return Book(
                epub=epub,
                title=divide_title(title, body),
                isbn=_read_isbn(package),
                language=language,
                toc=toc,
                body=body,
                text_files=text_files,
                warnings=unused + warnings,
            )
    raise archive.error(
        "it has no table of contents with an entry that points to its text"
    )


def _read_isbn(package: etree._Element) -> str:
    """Return the first identifier that is an ISBN, or an empty text."""
    for identifier in package.iterfind(f".//{_DUBLIN_CORE}identifier"):
        text = re.sub(r"[\s-]", "", identifier.text or "").upper()
        isbn = re.sub(r"^(URN:)?(ISBN:?)?", "", text)
        if _is_isbn(isbn):
            return isbn
    return ""


def _is_isbn(text: str) -> bool:
    """Tell whether the check digit is right: other numbers have 10 digits too."""
    if re.fullmatch(r"97[89][0-9]{10}", text):
        return sum(int(c) * (1, 3)[i % 2] for i, c in enumerate(text)) % 10 == 0
    if re.fullmatch(r"[0-9]{9}[0-9X]", text):
        digits = [10 if c == "X" else int(c) for c in text]
        return sum(d * (10 - i) for i, d in enumerate(digits)) % 11 == 0
    return False


@dataclass(frozen=True)
class _Link:
    """A table-of-contents entry as written: `href` is not resolved yet."""

    title: str
    href: str | None
    children: list[_Link]


def _read_nav(document: etree._Element) -> list[_Link]:
    for nav in document.iter(f"{XHTML}nav"):
        if "toc" in nav.get(EPUB_TYPE, "").split():
            return list(_read_nav_list(nav))
    return []


def _read_nav_list(parent: etree._Element) -> Iterator[_Link]:
    for item in parent.iterfind(f"{XHTML}ol/{XHTML}li"):
        label = item.find(f"{XHTML}a")
        href = label.get("href") if label is not None else None
        if label is None:
            label = item.find(f"{XHTML}span")
        yield _Link(_read_title(label), href, list(_read_nav_list(item)))


def _read_ncx(document: etree._Element) -> list[_Link]:
    nav_map = document.find(f"{_NCX}navMap")
    return list(_read_nav_points(nav_map)) if nav_map is not None else []


def _read_nav_points(parent: etree._Element) -> Iterator[_Link]:
    for point in parent.iterfind(f"{_NCX}navPoint"):
        content = point.find(f"{_NCX}content")
        yield _Link(
            _read_title(point.find(f"{_NCX}navLabel/{_NCX}text")),
            content.get("src") if content is not None else None,
            list(_read_nav_points(point)),
        )


def _read_title(label: etree._Element | None) -> str:
    return " ".join("".join(label.itertext()).split()) if label is not None else ""


def _locate_entries(
    archive: _Archive,
    toc_name: str,
    links: list[_Link],
    targets: dict[str, etree._Element],
    warnings: list[str],
) -> list[TocEntry]:
    """Return the entries with their targets, and add to `warnings` what is ignored.

    An entry for a missing file is left out. When it holds other entries, it stays
    without a target instead, so that they keep their level.
    """
    entries = []
    for link in links:
        target = None
        if link.href is not None:
            target = _find_target(archive, toc_name, link.title, link.href, targets)
            if target is None:
                warnings.append(
                    f'The table-of-contents entry "{link.title}" is ignored, because '
                    f"it points to {link.href}, which is not a file in the EPUB."
                )
        children = _locate_entries(
            archive, toc_name, link.children, targets, warnings
        )
        if children or target is not None or link.href is None:
            entries.append(TocEntry(link.title, target, children))
    return entries


def _find_target(
    archive: _Archive,
    toc_name: str,
    title: str,
    href: str,
    targets: dict[str, etree._Element],
) -> etree._Element | None:
    """Return the place that an entry points to, or `None` when its file is missing.

    An entry for a file that exists, but not for a place in the text, is an error:
    ignoring it would hide that a chapter is not divided, or that its text is not read.
    """
    name, fragment = resolve_link(toc_name, href)
    target = targets.get(write_address(name, fragment))
    if target is not None or not archive.has(name):
        return target
    is_read = write_address(name) in targets
    reason = f"has no anchor {fragment}" if is_read else "is not in the reading order"
    raise archive.error(
        f'the table-of-contents entry "{title}" points to {href}, but {name} {reason}'
    )


def _list_places(toc: list[TocEntry]) -> Iterator[tuple[str, etree._Element]]:
    """Yield the title and the target of each entry that has one, from top to bottom."""
    for entry in toc:
        if entry.target is not None:
            yield entry.title, entry.target
        yield from _list_places(entry.children)


def _find_order_flaw(
    places: list[tuple[str, etree._Element]], targets: dict[str, etree._Element]
) -> str | None:
    """Return a warning when the entries are not in reading order, or else `None`.

    `places` is what `_list_places` yields, and `targets` holds all targets in
    reading order. The warning names the first two neighbours in the wrong order.
    """
    positions = {element: number for number, element in enumerate(targets.values())}
    for (title, target), (next_title, next_target) in itertools.pairwise(places):
        if positions[next_target] < positions[target]:
            return (
                "The table of contents does not follow the reading order: it lists "
                f'"{title}" before "{next_title}", which comes earlier in the text. '
                "The chapter files are in reading order."
            )
    return None
