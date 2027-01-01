"""Connects the links of a chapter file to footnotes and to other chapter files."""

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

from exocampus.source.note_markup import (
    BACK_LINKS,
    NOTE_REFERENCES,
    NOTES,
    SINGLE_NOTES,
    is_note_link,
)
from exocampus.source.xhtml import BLOCK_NAMES, is_link_in_book

# Names in the input and the output of `connect_links`, which describes them.
TYPES = "epub-type"
REFERENCE_TAG = "noteref"
NOTE_NUMBER = "note"

# GitHub reads a footnote in these, but not in a heading or a table, for example.
_NOTE_ELEMENTS = {"aside", "div", "li", "p", "section"}
_AROUND_NOTES = set(
    "address article aside blockquote body center div figure footer header li main nav "
    "ol section ul [document]".split()
)


@dataclass
class _Note:
    """A possible footnote: the element with its body, and the links that open it."""

    element: Tag
    references: list[Tag] = field(default_factory=list)


def connect_links(
    soup: BeautifulSoup,
    file_name: str,
    files: Mapping[str, str],
    stays_html: Callable[[Tag], bool],
) -> None:
    """Turn the links inside the book into footnotes, links between files, or text.

    `soup` is the text of the chapter file `file_name`. Every `<a>` in it has an
    `href`, only blocks have an `id`, and both are as in `Book.body`. The attribute
    `TYPES` of an element holds its values of `epub:type` and `role`. `files` maps
    each address to the chapter file that holds the place. `stays_html` tells whether
    an element is written in a form in which Markdown reads no footnotes.

    - A link that the book marks as a footnote reference, to a note in this file,
      becomes a footnote. Its number, and the links from the note back to it, go. An
      empty `REFERENCE_TAG` takes its place, and the note is a `<div>`. Both have the
      number of the footnote in this file, from 1, in the attribute `NOTE_NUMBER`.
    - Any other link to a place in another file becomes a link to that file.
    - The rest become text, because Markdown has no name for a place inside a file.
    """
    links = [link for link in soup.find_all("a") if is_link_in_book(str(link["href"]))]
    if not links:
        return
    targets: dict[str, Tag] = {}
    for element in soup.find_all(id=True):
        for address in str(element["id"]).split():
            targets.setdefault(address, element)

    local_links = [link for link in links if files.get(str(link["href"])) == file_name]
    notes = _find_notes(soup, local_links, targets, stays_html)
    for note in notes:
        _remove_back_links(note, targets)
    for number, note in enumerate(notes, 1):
        _number_note(soup, note, str(number))
    _take_notes_out_of_lists(soup, notes)

    for link in links:
        if link.decomposed or link.parent is None:
            continue
        file = files.get(str(link["href"]), file_name)
        if file == file_name:
            link.unwrap()
        else:
            link["href"] = file
    # Text in several pieces would hide from the converter what has to be escaped.
    soup.smooth()


def _find_notes(
    soup: BeautifulSoup,
    links: Iterable[Tag],
    targets: Mapping[str, Tag],
    stays_html: Callable[[Tag], bool],
) -> list[_Note]:
    """Return the footnotes in the order of their first references."""
    references = [
        link for link in links if not _get_types(link).isdisjoint(NOTE_REFERENCES)
    ]
    if not references:
        return []
    # Tags are compared by identity here: bs4 compares and hashes their whole content.
    kept_html = {id(element) for element in soup.find_all(True) if stays_html(element)}
    opened = {id(targets.get(str(link["href"]))) for link in references}
    notes: dict[int, _Note] = {}
    for link in references:
        element = _find_note_element(str(link["href"]), targets, opened)
        around = {id(parent) for parent in link.parents}
        if (
            element is not None
            and kept_html.isdisjoint(around)
            and id(element) not in around
            and _can_be_note(element, kept_html)
        ):
            notes.setdefault(id(element), _Note(element)).references.append(link)
    return [
        note
        for note in notes.values()
        if notes.keys().isdisjoint(id(parent) for parent in note.element.parents)
    ]


def _find_note_element(
    address: str, targets: Mapping[str, Tag], opened: set[int]
) -> Tag | None:
    """Return the element with the whole note that a reference points to.

    The target can also be the first thing inside it. `opened` holds the `id()` of the
    target of every reference: an element with several of them is not a single note.
    """
    target = targets.get(address)
    # Without a fragment, the address is that of a whole file.
    if target is None or "#" not in address:
        return None
    element = target
    while element.name != "li" and _get_types(element).isdisjoint(SINGLE_NOTES):
        parent = element.parent
        if parent is None or not _is_first_content(element):
            is_file = any("#" not in name for name in str(target["id"]).split())
            return None if is_file else target
        element = parent
    parts = element.find_all(id=True) if element is not target else []
    if any(part is not target and id(part) in opened for part in parts):
        return target
    return element


def _is_first_content(element: Tag) -> bool:
    return all(
        not isinstance(sibling, Tag) and not str(sibling).strip()
        for sibling in element.previous_siblings
    )


def _can_be_note(element: Tag, kept_html: set[int]) -> bool:
    return (
        element.name in _NOTE_ELEMENTS
        and all(
            parent.name in _AROUND_NOTES and id(parent) not in kept_html
            for parent in element.parents
        )
        and _shows_something(element)
    )


def _remove_back_links(note: _Note, targets: Mapping[str, Tag]) -> None:
    """Remove the links from a note to its references, where no text is lost."""
    around = {id(_find_block(reference)) for reference in note.references}
    is_marked = any(
        not _get_types(element).isdisjoint(NOTES)
        for element in [note.element, *note.element.parents]
    )
    for link in note.element.find_all("a"):
        types = _get_types(link)
        href = str(link["href"])
        if not types.isdisjoint(NOTE_REFERENCES):
            continue
        is_back_link = (
            not types.isdisjoint(BACK_LINKS) or id(targets.get(href)) in around
        )
        if (
            not is_back_link
            or not is_note_link(types, href, link.get_text(), is_in_note=is_marked)
            or link.find("img") is not None
        ):
            continue
        # In "1. Ink", the period would be left over.
        following = link.next_sibling
        if isinstance(following, Tag) or re.match(r"[\w\s]|\Z", str(following or "")):
            link.decompose()


def _number_note(soup: BeautifulSoup, note: _Note, number: str) -> None:
    marks = []
    for link in note.references:
        mark = soup.new_tag(REFERENCE_TAG, attrs={NOTE_NUMBER: number})
        link.insert_after(mark)
        marks.append(mark)
        is_number = is_note_link(
            _get_types(link), str(link["href"]), link.get_text(), is_in_note=False
        )
        if is_number and link.find("img") is None:
            link.decompose()
    for mark in marks:
        # GitHub raises the number itself.
        while (wrapper := mark.parent) is not None:
            if wrapper.name in BLOCK_NAMES or _shows_something(wrapper):
                break
            wrapper.unwrap()
    note.element[NOTE_NUMBER] = number


def _take_notes_out_of_lists(soup: BeautifulSoup, notes: Iterable[_Note]) -> None:
    """Make the elements of the notes `<div>`s, and divide the lists around them.

    The items that stay keep their numbers.
    """
    lists = {
        id(note.element.parent): note.element.parent
        for note in notes
        if note.element.name == "li"
    }
    for note in notes:
        note.element.name = "div"
    for parent in lists.values():
        if parent is None or parent.name not in ("ol", "ul"):
            continue
        name = parent.name
        attributes = {key: str(value) for key, value in parent.attrs.items()}
        start = str(attributes.get("start", ""))
        number = int(start) if start.isdecimal() else 1
        children = [child.extract() for child in list(parent.children)]
        parent.name = "div"
        parent.attrs = {}
        part = None
        for child in children:
            if isinstance(child, Tag) and NOTE_NUMBER in child.attrs:
                parent.append(child)
                part = None
            elif isinstance(child, Tag) or str(child).strip():
                if part is None:
                    part = soup.new_tag(name, attrs=attributes)
                    if name == "ol":
                        part["start"] = str(number)
                    parent.append(part)
                part.append(child)
            number += isinstance(child, Tag)


def _get_types(element: Tag) -> set[str]:
    return set(str(element.get(TYPES, "")).split())


def _shows_something(element: Tag) -> bool:
    """Tell whether an element holds more than footnote references and space."""
    return bool(element.get_text().strip()) or element.find("img") is not None


def _find_block(element: Tag) -> Tag | None:
    """Return the innermost block around an element."""
    return next((tag for tag in element.parents if tag.name in BLOCK_NAMES), None)
