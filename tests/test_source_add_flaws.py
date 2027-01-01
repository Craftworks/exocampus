"""Tests of how `exocampus source add` treats an EPUB that has a flaw."""

from pathlib import Path

import pytest
from conftest import Host
from epub_builder import build_epub, nav_entry, ncx_entry

AES = "http://www.w3.org/2001/04/xmlenc#aes256-cbc"
FONT_OBFUSCATION = "http://www.idpf.org/2008/embedding"


@pytest.mark.parametrize(
    ("uri", "name"),
    [
        ("OEBPS/text/a%20b.xhtml", "OEBPS/text/a b.xhtml"),
        ("OEBPS/toc/nav.xhtml", "OEBPS/toc/nav.xhtml"),
        ("OEBPS/css/book.css", "OEBPS/css/book.css"),
    ],
)
def test_encrypted_content_is_refused(
    host: Host, exogram: Path, uri: str, name: str
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {
            "a b.xhtml": b'<html xmlns="http://www.w3.org/1999/xhtml"><head>'
            b'<link rel="stylesheet" href="../css/book.css"/></head>'
            b"<body><p>A.</p></body></html>"
        },
        nav=nav_entry("A", "../text/a%20b.xhtml"),
        stylesheets={"book.css": ""},
        encrypted={"OEBPS/fonts/f.otf": FONT_OBFUSCATION, uri: AES},
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert f"{epub} cannot be added: it has DRM, because {name} is" in result.stderr
    assert "without DRM" in result.stderr
    assert list(exogram.iterdir()) == []


def test_obfuscated_fonts_are_accepted(host: Host, exogram: Path) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {"a.xhtml": "<p>A.</p>"},
        nav=nav_entry("A", "../text/a.xhtml"),
        encrypted={
            "OEBPS/fonts/f.otf": FONT_OBFUSCATION,
            "OEBPS/fonts/g.otf": "http://ns.adobe.com/pdf/enc#RC",
        },
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.stderr == ""
    assert result.returncode == 0
    assert (exogram / "texts" / "book" / "001.md").exists()


def test_entry_for_a_missing_file_is_left_out_with_a_warning(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {
            "a.xhtml": "<h1>A</h1>",
            "between.xhtml": "<p>Between.</p>",
            "b.xhtml": "<h1>B</h1>",
        },
        # The lost entry inside A is the only one at its level, so without it the
        # table of contents has one level, and --toc-depth is not needed.
        nav=nav_entry(
            "A", "../text/a.xhtml", nav_entry("Inner", "../text/inner.xhtml#i")
        )
        + nav_entry("Lost", "../text/lost.xhtml")
        + nav_entry("B", "../text/b.xhtml"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 0
    inner, lost = result.stderr.splitlines()
    assert inner.startswith('Warning: The table-of-contents entry "Inner" ')
    assert "../text/inner.xhtml#i" in inner
    assert lost.startswith('Warning: The table-of-contents entry "Lost" ')
    assert "../text/lost.xhtml" in lost
    assert read_chapter_files(exogram) == {
        "001.md": "# A\n\nBetween.\n",
        "002.md": "# B\n",
    }


def test_entries_inside_one_for_a_missing_file_keep_their_level(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {"a.xhtml": "<h1>A</h1>", "b.xhtml": "<h1>B</h1>"},
        nav=nav_entry(
            "Part",
            "../text/part.xhtml",
            nav_entry("A", "../text/a.xhtml") + nav_entry("B", "../text/b.xhtml"),
        ),
    )

    result = host.run("source", "add", str(epub), "--id", "book", "--toc-depth", "2")

    assert result.returncode == 0
    assert '"Part"' in result.stderr
    assert read_chapter_files(exogram) == {"001.md": "# A\n", "002.md": "# B\n"}


@pytest.mark.parametrize(
    ("target", "reason"),
    [
        (
            "../text/a.xhtml#lost",
            "points to ../text/a.xhtml#lost, but OEBPS/text/a.xhtml has no anchor lost",
        ),
        (
            "nav.xhtml",
            "points to nav.xhtml, but OEBPS/toc/nav.xhtml is not in the reading order",
        ),
    ],
)
def test_entry_for_a_missing_place_in_an_existing_file_is_refused(
    host: Host, exogram: Path, target: str, reason: str
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {"a.xhtml": "<h1>A</h1>"},
        nav=nav_entry("A", "../text/a.xhtml") + nav_entry("Lost", target),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert f'the table-of-contents entry "Lost" {reason}' in result.stderr
    assert list(exogram.iterdir()) == []


def test_order_that_differs_from_the_reading_order_gives_a_warning(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {
            "a.xhtml": "<h1>A</h1>",
            "b.xhtml": '<h1>B</h1><h2 id="x">X</h2><h2 id="y">Y</h2>',
            "c.xhtml": "<h1>C</h1>",
        },
        nav=nav_entry("A", "../text/a.xhtml")
        + nav_entry("C", "../text/c.xhtml")
        + nav_entry("B", "../text/b.xhtml"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 0
    assert result.stderr == (
        "Warning: The table of contents does not follow the reading order: it lists "
        '"C" before "B", which comes earlier in the text. The chapter files are in '
        "reading order.\n"
    )
    assert read_chapter_files(exogram) == {
        "001.md": "# A\n",
        "002.md": "# B\n\n## X\n\n## Y\n",
        "003.md": "# C\n",
    }


@pytest.mark.parametrize(
    ("first", "second", "is_warned"), [("x", "y", False), ("y", "x", True)]
)
def test_order_of_entries_inside_one_file_is_compared(
    host: Host, exogram: Path, first: str, second: str, is_warned: bool
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {"a.xhtml": '<h1 id="a">A</h1><h2 id="x">X</h2><h2 id="y">Y</h2>'},
        nav=nav_entry(
            "A",
            "../text/a.xhtml#a",
            # Two entries for one place are in order.
            nav_entry("Top", "../text/a.xhtml#a")
            + nav_entry("One", f"../text/a.xhtml#{first}")
            + nav_entry("Two", f"../text/a.xhtml#{second}"),
        ),
    )

    result = host.run("source", "add", str(epub), "--id", "book", "--toc-depth", "1")

    assert result.returncode == 0
    assert ('lists "One" before "Two"' in result.stderr) == is_warned
    assert ("Warning" in result.stderr) == is_warned


def test_unusable_table_of_contents_is_replaced_by_the_ncx_with_a_warning(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {"a.xhtml": "<h1>A</h1>"},
        nav=nav_entry("A", "../text/lost.xhtml"),
        ncx=ncx_entry("A", "../text/a.xhtml"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 0
    assert result.stderr == (
        "Warning: The table of contents in OEBPS/toc/nav.xhtml is not used, because "
        "none of its entries points to the text.\n"
    )
    assert read_chapter_files(exogram) == {"001.md": "# A\n"}


def test_entry_can_point_to_the_root_of_a_file(host: Host, exogram: Path) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {
            "a.xhtml": b'<html xmlns="http://www.w3.org/1999/xhtml" id="top">'
            b"<body><h1>A</h1></body></html>"
        },
        nav=nav_entry("A", "../text/a.xhtml#top"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.stderr == ""
    assert read_chapter_files(exogram) == {"001.md": "# A\n"}


def test_empty_language_before_the_stated_one_is_skipped(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        {"a.xhtml": "<h1>A</h1>"},
        nav=nav_entry("A", "../text/a.xhtml"),
        language="<dc:language/><dc:language>en</dc:language>",
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.stderr == ""
    record = (exogram / "texts" / "book" / "source.yaml").read_text(encoding="utf-8")
    assert "language: en\n" in record


def read_chapter_files(exogram: Path) -> dict[str, str]:
    """Map the name of each chapter file of the source `book` to its text."""
    return {
        file.name: file.read_text(encoding="utf-8")
        for file in (exogram / "texts" / "book").glob("*.md")
    }
