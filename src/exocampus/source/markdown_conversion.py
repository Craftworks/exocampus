"""Converts the text of chapter files to Markdown."""

from bs4 import BeautifulSoup, Tag
from lxml import etree
from markdownify import ATX, BACKSLASH, MarkdownConverter

from exocampus.source.chapters import ChapterFile


def convert_to_markdown(chapter_files: list[ChapterFile]) -> dict[str, str]:
    """Return the Markdown of each chapter file by file name, in the given order.

    The Markdown is CommonMark and holds no text that the book does not contain.
    """
    converter = _Converter(
        heading_style=ATX,
        # Trailing spaces would be invisible in a diff, and editors remove them.
        newline_style=BACKSLASH,
        escape_misc=True,
    )
    return {file.name: _convert(converter, file.text) for file in chapter_files}


class _Converter(MarkdownConverter):
    def convert_q(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Leave out the quotation marks, which the book does not contain."""
        return text


def _convert(converter: MarkdownConverter, text: etree._Element) -> str:
    soup = BeautifulSoup(etree.tostring(text, encoding="unicode"), "xml")
    return converter.convert_soup(soup).strip("\n") + "\n"
