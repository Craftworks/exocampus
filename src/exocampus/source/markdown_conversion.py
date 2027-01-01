"""Converts the text of chapter files to Markdown."""

from bs4 import BeautifulSoup, Tag
from lxml import etree
from markdownify import ATX, MarkdownConverter

from exocampus.source.chapters import ChapterFile

_BLOCK_TAGS = ["p", "h1", "h2", "h3", "h4", "h5", "h6"]
_INLINE_TAGS = ["a", "b", "strong", "i", "em", "s", "del", "code", "kbd", "samp"]


def convert_to_markdown(chapter_files: list[ChapterFile]) -> dict[str, str]:
    """Return the Markdown of each chapter file by file name, in the given order.

    Headings keep their level, and headings and paragraphs hold no text that the
    book does not contain. Other structures get the default form of markdownify,
    which can lose their meaning.
    """
    # The default notation for a line break is two spaces. Keep it: a backslash at
    # the end of a paragraph would be read as text.
    converter = _Converter(heading_style=ATX, escape_misc=True)
    return {file.name: _convert(converter, file.text) for file in chapter_files}


class _Converter(MarkdownConverter):
    def convert_q(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Leave out the quotation marks, which the book does not contain."""
        return text


def _convert(converter: MarkdownConverter, text: etree._Element) -> str:
    soup = BeautifulSoup(etree.tostring(text, encoding="unicode"), "xml")
    # Inline Markdown cannot span blocks: "**# Title**" is no longer a heading.
    # Start from the blocks: a search inside every inline element is far slower.
    for block in soup.find_all(_BLOCK_TAGS):
        for parent in list(block.parents):
            if parent.name in _INLINE_TAGS:
                parent.unwrap()
    return converter.convert_soup(soup).strip("\n") + "\n"
