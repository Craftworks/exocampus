"""Tests of the text that `exocampus source add` writes to Exogram."""

import hashlib
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any

import pytest
import yaml
from conftest import Host
from epub_builder import build_epub, nav_entry, ncx_entry

ONE_CHAPTER = nav_entry("A", "../text/a.xhtml")


@pytest.fixture
def exogram(host: Host) -> Path:
    """An empty Exogram that the host is configured to use."""
    directory = host.home / "exogram"
    directory.mkdir()
    host.write_config(f'exogram_path = "{directory}"\n')
    return directory


@pytest.mark.parametrize("kind", ["nav", "ncx"])
def test_book_is_written_as_one_file_per_chapter(
    host: Host, exogram: Path, kind: str
) -> None:
    entry = {"nav": nav_entry, "ncx": ncx_entry}[kind]
    entries = entry("Seeds", "../text/a.xhtml") + entry("Water", "../text/b.xhtml")
    epub = build_epub(
        host.home / "book.epub",
        {
            "a.xhtml": "<h1>Seeds</h1><p>Fold the paper.</p><h2>Soil</h2><p>Ink.</p>",
            "b.xhtml": "<h1>Water</h1><p>Pour slowly.</p>",
        },
        nav=entries if kind == "nav" else "",
        ncx=entries if kind == "ncx" else "",
    )

    result = host.run("source", "add", str(epub), "--id", "paper-garden")

    directory = exogram / "texts" / "paper-garden"
    assert result.stderr == ""
    assert result.returncode == 0
    assert str(directory) in result.stdout
    assert {file.name for file in directory.iterdir()} == {
        "001.md",
        "002.md",
        "source.yaml",
    }
    assert (directory / "001.md").read_text(encoding="utf-8") == (
        "# Seeds\n\nFold the paper.\n\n## Soil\n\nInk.\n"
    )
    assert (directory / "002.md").read_text(encoding="utf-8") == (
        "# Water\n\nPour slowly.\n"
    )
    assert yaml.safe_load((directory / "source.yaml").read_text(encoding="utf-8")) == {
        "format_version": 1,
        "epub_sha256": hashlib.sha256(epub.read_bytes()).hexdigest(),
        "language": "en",
        "chapter_level": 1,
    }


def add_book(
    host: Host, bodies: dict[str, str | bytes], nav: str, *, language: str = "en"
) -> dict[str, str]:
    """Add a book as `book` and return the text of each file written for it."""
    epub = build_epub(
        host.home / "book.epub",
        bodies,
        nav=nav,
        language=f"<dc:language>{language}</dc:language>",
    )
    result = host.run("source", "add", str(epub), "--id", "book")
    assert result.stderr == ""
    assert result.returncode == 0
    directory = host.home / "exogram" / "texts" / "book"
    return {
        file.name: file.read_text(encoding="utf-8") for file in directory.iterdir()
    }


def test_files_are_numbered_in_reading_order(host: Host, exogram: Path) -> None:
    files = add_book(
        host,
        {"a.xhtml": "<p>First.</p>", "b.xhtml": "<p>Second.</p>"},
        nav_entry("B", "../text/b.xhtml") + nav_entry("A", "../text/a.xhtml"),
    )

    assert files["001.md"] == "First.\n"
    assert files["002.md"] == "Second.\n"


def test_epub_3_table_of_contents_is_preferred_to_ncx(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "book.epub",
        {"a.xhtml": "<p>First.</p>", "b.xhtml": "<p>Second.</p>"},
        nav=nav_entry("A", "../text/a.xhtml") + nav_entry("B", "../text/b.xhtml"),
        ncx=ncx_entry("A", "../text/a.xhtml"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 0
    assert (exogram / "texts" / "book" / "002.md").exists()


def test_text_outside_the_table_of_contents_is_kept(host: Host, exogram: Path) -> None:
    files = add_book(
        host,
        {
            "front.xhtml": "<p>For the moths.</p>",
            "a.xhtml": "<p>First.</p>",
            "back.xhtml": "<p>Printed nowhere.</p>",
        },
        ONE_CHAPTER,
    )

    assert files.keys() == {"000.md", "001.md", "source.yaml"}
    assert files["000.md"] == "For the moths.\n"
    assert files["001.md"] == "First.\n\nPrinted nowhere.\n"


def test_chapters_inside_one_file_are_separated(host: Host, exogram: Path) -> None:
    files = add_book(
        host,
        {
            "a.xhtml": '<section><h1 id="one">One</h1><p>Uno.</p>'
            '<div><h1><a name="two"></a>Two</h1><p>Dos.</p></div>'
            '<p><span id="three%20">Three</span> begins.</p><p>Tres.</p></section>'
        },
        nav_entry("One", "../text/a.xhtml#one")
        + nav_entry("Two", "../text/a.xhtml#two")
        + nav_entry("Three", "../text/a.xhtml#three%2520"),
    )

    assert files.keys() == {"001.md", "002.md", "003.md", "source.yaml"}
    assert files["001.md"] == "# One\n\nUno.\n"
    assert files["002.md"] == "# Two\n\nDos.\n"
    assert files["003.md"] == "Three begins.\n\nTres.\n"


def test_chapter_that_starts_inside_a_paragraph_is_cut_there(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {"a.xhtml": '<p>The end. <b id="two">Two</b> begins.</p>'},
        nav_entry("One", "../text/a.xhtml") + nav_entry("Two", "../text/a.xhtml#two"),
    )

    assert files["001.md"] == "The end.\n"
    assert files["002.md"] == "**Two** begins.\n"


def test_chapter_that_starts_inside_a_table_is_cut_there(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {
            "a.xhtml": "<table><tr><td><p>The end.</p>"
            '<h1 id="two">Two</h1><p>Begins.</p></td></tr></table>'
        },
        ONE_CHAPTER + nav_entry("Two", "../text/a.xhtml#two"),
    )

    assert "The end." in files["001.md"]
    assert "Two" not in files["001.md"]
    assert "Two" in files["002.md"]
    assert "Begins." in files["002.md"]
    assert "The end." not in files["002.md"]


def test_encoded_number_sign_belongs_to_the_file_name(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {"a#1.xhtml": '<p>Before.</p><p id="s">After.</p>'},
        nav_entry("A", "../text/a%231.xhtml#s"),
    )

    assert files["000.md"] == "Before.\n"
    assert files["001.md"] == "After.\n"


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        ("<p>a&nbsp;b &mdash; c &lt;T&gt; d</p>", "a\u00a0b — c \\<T\\> d\n"),
        ("<p>one <!-- hidden -->two</p>", "one two\n"),
        ("<p>one <?page 7?>two</p>", "one two\n"),
        ("<p><![CDATA[a &nbsp; b]]></p>", "a \\&nbsp; b\n"),
        ("<p>He said <q>go</q>.</p>", "He said go.\n"),
        ("<p>1. Not a list</p>", "1\\. Not a list\n"),
        ("<h1>Paper<br/>Garden</h1>", "# Paper Garden\n"),
        ("<p>one<br/>two</p>", "one  \ntwo\n"),
        ("<p>one<br/></p><p><br/></p><p>two</p>", "one\n\ntwo\n"),
        ("<p><b><br/></b>x</p>", "x\n"),
        ('<a href="b.xhtml"><h1>Paper</h1></a><p>x</p>', "# Paper\n\nx\n"),
        ("<b><i><h2>Paper</h2></i></b>", "## Paper\n"),
        ("<b><p>one</p><p>two</p></b>", "one\n\ntwo\n"),
        ("<h6>Deep</h6><p>紙の庭。</p>", "###### Deep\n\n紙の庭。\n"),
    ],
)
def test_text_is_neither_lost_nor_added(
    host: Host, exogram: Path, body: str, markdown: str
) -> None:
    files = add_book(host, {"a.xhtml": body}, ONE_CHAPTER)

    assert files["001.md"] == markdown


def test_file_in_utf_16_is_read(host: Host, exogram: Path) -> None:
    document = (
        '<?xml version="1.0" encoding="UTF-16"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head/>'
        "<body><p>紙&nbsp;庭</p></body></html>"
    )

    files = add_book(
        host,
        {"a.xhtml": document.encode("utf-16")},
        ONE_CHAPTER,
    )

    assert files["001.md"] == "紙\u00a0庭\n"


def test_language_stays_text_in_source_yaml(host: Host, exogram: Path) -> None:
    files = add_book(
        host,
        {"a.xhtml": "<p>Hei.</p>"},
        ONE_CHAPTER,
        language=" no ",
    )

    assert yaml.safe_load(files["source.yaml"])["language"] == "no"


def test_same_epub_gives_identical_output_in_two_exograms(tmp_path: Path) -> None:
    outputs: list[dict[str, bytes]] = []
    for name in ["one", "two"]:
        host = Host(home=tmp_path / name)
        exogram = host.home / "exogram"
        exogram.mkdir(parents=True)
        host.write_config(f'exogram_path = "{exogram}"\n')
        epub = build_epub(
            host.home / f"{name}.epub",
            {"a.xhtml": "<h1>A</h1><p>First.</p>", "b.xhtml": "<p>Second.</p>"},
            nav=nav_entry("A", "../text/a.xhtml") + nav_entry("B", "../text/b.xhtml"),
        )
        # The ZIP records the time of writing, so both runs need the same bytes.
        if outputs:
            epub.write_bytes((tmp_path / "one" / "one.epub").read_bytes())
        assert host.run("source", "add", str(epub), "--id", "book").returncode == 0
        outputs.append(
            {
                str(file.relative_to(exogram)): file.read_bytes()
                for file in exogram.rglob("*")
                if file.is_file()
            }
        )

    assert outputs[0] == outputs[1]
    assert outputs[0].keys() == {
        "texts/book/001.md",
        "texts/book/002.md",
        "texts/book/source.yaml",
    }


@pytest.mark.parametrize(
    "source_id", ["", "Quiet", "quiet_review", "quiet review", "../quiet", "静か", "a\n"]
)
def test_invalid_id_is_refused(host: Host, exogram: Path, source_id: str) -> None:
    epub = build_epub(host.home / "b.epub", {"a.xhtml": "<p>A.</p>"}, nav=ONE_CHAPTER)

    result = host.run("source", "add", str(epub), "--id", source_id)

    assert_refused(result, exogram)
    assert "lowercase" in result.stderr


def test_missing_id_is_named(host: Host, exogram: Path) -> None:
    epub = build_epub(host.home / "b.epub", {"a.xhtml": "<p>A.</p>"}, nav=ONE_CHAPTER)

    result = host.run("source", "add", str(epub))

    assert_refused(result, exogram)
    assert "--id" in result.stderr


def test_exogram_that_cannot_be_written_is_named(host: Host, exogram: Path) -> None:
    # A file in place of the directory stops the writing for every user, root too.
    (exogram / "texts").write_text("", encoding="utf-8")
    epub = build_epub(host.home / "b.epub", {"a.xhtml": "<p>A.</p>"}, nav=ONE_CHAPTER)

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert "cannot be written" in result.stderr
    assert str(exogram / "texts" / "book") in result.stderr
    assert "Traceback" not in result.stderr


def test_id_in_use_leaves_the_existing_text(host: Host, exogram: Path) -> None:
    add_book(host, {"a.xhtml": "<p>Old.</p>"}, ONE_CHAPTER)
    directory = exogram / "texts" / "book"
    epub = build_epub(host.home / "b.epub", {"a.xhtml": "<p>New.</p>"}, nav=ONE_CHAPTER)

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert str(directory) in result.stderr
    assert "Traceback" not in result.stderr
    assert (directory / "001.md").read_text(encoding="utf-8") == "Old.\n"


@pytest.mark.parametrize(
    ("book", "reason"),
    [
        ({"nav": nav_entry("Part", "../text/a.xhtml", ONE_CHAPTER)}, "several levels"),
        ({"nav": ""}, "no table of contents"),
        ({"nav": nav_entry("Lost", "../text/lost.xhtml")}, '"Lost"'),
        ({"nav": nav_entry("Lost", "../text/a.xhtml#lost")}, '"Lost"'),
        ({"nav": "<li><span>Unlinked</span></li>"}, "no table of contents"),
        ({"nav": ONE_CHAPTER, "language": ""}, "language"),
        ({"nav": ONE_CHAPTER, "bodies": {"a.xhtml": "<p>&unknown;</p>"}}, "a.xhtml"),
        ({"nav": ONE_CHAPTER, "bodies": {"a.xhtml": b"<html/>"}}, "a.xhtml"),
        ({"nav": ONE_CHAPTER, "bodies": {"a.xhtml": b"\xff\xfe<"}}, "a.xhtml"),
    ],
)
def test_book_that_cannot_be_divided_is_refused(
    host: Host, exogram: Path, book: dict[str, Any], reason: str
) -> None:
    arguments: dict[str, Any] = {"bodies": {"a.xhtml": "<p>A.</p>"}} | book
    epub = build_epub(host.home / "b.epub", **arguments)

    result = host.run("source", "add", str(epub), "--id", "book")

    assert_refused(result, exogram)
    assert reason in result.stderr


@pytest.mark.parametrize("content", [None, b"not a ZIP"], ids=["missing", "not a ZIP"])
def test_file_that_is_not_an_epub_is_named(
    host: Host, exogram: Path, content: bytes | None
) -> None:
    path = host.home / "b.epub"
    if content is not None:
        path.write_bytes(content)

    result = host.run("source", "add", str(path), "--id", "book")

    assert_refused(result, exogram)
    assert str(path) in result.stderr


def assert_refused(result: CompletedProcess[str], exogram: Path) -> None:
    """Check that the command stopped with an error and wrote nothing."""
    assert result.returncode == 1
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert list(exogram.iterdir()) == []
