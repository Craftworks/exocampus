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
# Added to a book whose test is not about headings, so that the text of the other
# chapters stays as it is.
HEADING_BODY = "<h1>End</h1>"
HEADING_ENTRY = nav_entry("End", "../text/end.xhtml")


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
    host: Host,
    bodies: dict[str, str | bytes],
    nav: str,
    *options: str,
    language: str = "en",
) -> dict[str, str]:
    """Add a book as `book` and return the text of each file written for it."""
    epub = build_epub(
        host.home / "book.epub",
        bodies,
        nav=nav,
        language=f"<dc:language>{language}</dc:language>",
    )
    result = host.run("source", "add", str(epub), "--id", "book", *options)
    assert result.stderr == ""
    assert result.returncode == 0
    directory = host.home / "exogram" / "texts" / "book"
    return {
        file.name: file.read_text(encoding="utf-8") for file in directory.iterdir()
    }


def test_files_are_numbered_in_reading_order(host: Host, exogram: Path) -> None:
    files = add_book(
        host,
        {
            "a.xhtml": "<p>First.</p>",
            "b.xhtml": "<p>Second.</p>",
            "end.xhtml": HEADING_BODY,
        },
        nav_entry("B", "../text/b.xhtml")
        + nav_entry("A", "../text/a.xhtml")
        + HEADING_ENTRY,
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
            "a.xhtml": "<h1>First</h1>",
            "back.xhtml": "<p>Printed nowhere.</p>",
        },
        ONE_CHAPTER,
    )

    assert files.keys() == {"000.md", "001.md", "source.yaml"}
    assert files["000.md"] == "For the moths.\n"
    assert files["001.md"] == "# First\n\nPrinted nowhere.\n"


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
        {
            "a.xhtml": '<p>The end. <b id="two">Two</b> begins.</p>',
            "end.xhtml": HEADING_BODY,
        },
        ONE_CHAPTER + nav_entry("Two", "../text/a.xhtml#two") + HEADING_ENTRY,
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


TWO = '<h1 id="two">Two</h1>'


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(
            f"<table><tr><td>One<p>x</p>{TWO}<p>y</p></td></tr></table>",
            ["One\n\nx\n", "# Two\n\ny\n"],
            id="single cell",
        ),
        pytest.param(
            "<table><caption>Top</caption><tbody><tr><td>a</td><td>b</td></tr>"
            f"<tr><td>c</td><td>{TWO}d</td></tr></tbody></table>",
            ["Top\n\na\n\nb\n\nc\n", "# Two\n\nd\n"],
            id="heading in a later cell",
        ),
        pytest.param(
            f"<table><tr><td>a<table><tr><td>b</td><td>{TWO}</td></tr></table></td>"
            "<td>c</td></tr></table>",
            ["a\n\nb\n", "# Two\n\nc\n"],
            id="heading in a table inside a table",
        ),
        pytest.param(
            "<table><tr><td>a<table><tr><th>b</th><th>c</th></tr></table></td></tr>"
            f"</table>{TWO}",
            ["a\n\n| b | c |\n| --- | --- |\n", "# Two\n"],
            id="table inside a single cell",
        ),
        pytest.param(
            '<h1>One</h1><table><tr><th>a</th><th>b</th></tr><tr id="two">'
            "<td>c</td><td>d</td></tr></table>",
            [
                "# One\n\n| a | b |\n| --- | --- |\n",
                "|  |  |\n| --- | --- |\n| c | d |\n",
            ],
            id="table that is not for layout",
        ),
    ],
)
def test_chapter_in_the_middle_of_a_table(
    host: Host, exogram: Path, body: str, expected: list[str]
) -> None:
    files = add_book(
        host,
        {"a.xhtml": body},
        ONE_CHAPTER + nav_entry("Two", "../text/a.xhtml#two"),
    )

    assert [files["001.md"], files["002.md"]] == expected


def test_table_of_a_book_without_headings(host: Host, exogram: Path) -> None:
    """A table in which an entry starts is for layout, but not one after the start."""
    files = add_book(
        host,
        {
            "a.xhtml": '<p>One</p><table><tr><td>x</td><td>y</td></tr><tr><td id="two">'
            "Two</td><td>z</td></tr></table>",
            "b.xhtml": "<table><tr><th>a</th><th>b</th></tr></table><p>c</p>",
        },
        ONE_CHAPTER
        + nav_entry("Two", "../text/a.xhtml#two")
        + nav_entry("Three", "../text/b.xhtml"),
    )

    assert files["001.md"] == "# One\n\nx\n\ny\n"
    assert files["002.md"] == "# Two\n\nz\n"
    assert files["003.md"] == "| a | b |\n| --- | --- |\n\nc\n"


PARTS_BODIES: dict[str, str | bytes] = {
    "front.xhtml": "<p>For the moths.</p>",
    "part1.xhtml": "<h1>Part One</h1><p>On paper.</p>",
    "a.xhtml": '<h2>Seeds</h2><p>Fold.</p><h3 id="soil">Soil</h3><p>Ink.</p>',
    "note.xhtml": "<p>A note.</p>",
    "part2.xhtml": '<h1>Part Two</h1><h2 id="b">Water</h2><p>Pour.</p>',
}
PARTS_NAV = nav_entry(
    "Part One",
    "../text/part1.xhtml",
    nav_entry(
        "Seeds", "../text/a.xhtml", nav_entry("Soil", "../text/a.xhtml#soil")
    ),
) + nav_entry(
    "Part Two", "../text/part2.xhtml", nav_entry("Water", "../text/part2.xhtml#b")
)


@pytest.mark.parametrize(
    ("toc_depth", "expected"),
    [
        (
            1,
            [
                "For the moths.\n",
                "# Part One\n\nOn paper.\n\n## Seeds\n\nFold.\n\n### Soil\n\nInk.\n\n"
                "A note.\n",
                "# Part Two\n\n## Water\n\nPour.\n",
            ],
        ),
        (
            2,
            [
                "For the moths.\n",
                "# Part One\n\nOn paper.\n",
                "## Seeds\n\nFold.\n\n### Soil\n\nInk.\n\nA note.\n",
                "# Part Two\n",
                "## Water\n\nPour.\n",
            ],
        ),
        (
            3,
            [
                "For the moths.\n",
                "# Part One\n\nOn paper.\n",
                "## Seeds\n\nFold.\n",
                "### Soil\n\nInk.\n\nA note.\n",
                "# Part Two\n",
                "## Water\n\nPour.\n",
            ],
        ),
    ],
)
def test_book_in_parts_is_divided_at_the_given_level(
    host: Host, exogram: Path, toc_depth: int, expected: list[str]
) -> None:
    files = add_book(host, PARTS_BODIES, PARTS_NAV, "--toc-depth", str(toc_depth))

    assert yaml.safe_load(files.pop("source.yaml"))["chapter_level"] == toc_depth
    assert files == {f"{number:03}.md": text for number, text in enumerate(expected)}


@pytest.mark.parametrize("target", ["a.xhtml", "a.xhtml#a"])
def test_part_without_text_of_its_own_gets_no_file(
    host: Host, exogram: Path, target: str
) -> None:
    files = add_book(
        host,
        {"a.xhtml": '<div><h1 id="a">Seeds</h1><p>Fold.</p></div>'},
        nav_entry(
            "Part", f"../text/{target}", nav_entry("Seeds", "../text/a.xhtml#a")
        ),
        "--toc-depth",
        "2",
    )

    assert files.keys() == {"001.md", "source.yaml"}
    assert files["001.md"] == "# Seeds\n\nFold.\n"


def test_image_of_a_part_without_text_is_kept(host: Host, exogram: Path) -> None:
    """It opens the next file, or closes the last one when none follows."""
    files = add_book(
        host,
        {
            "one.xhtml": '<p><img src="1.png" alt="Part One"/></p>',
            "a.xhtml": "<h1>Seeds</h1>",
            "two.xhtml": '<p><img src="2.png" alt="Part Two"/></p>',
        },
        nav_entry("One", "../text/one.xhtml", nav_entry("Seeds", "../text/a.xhtml"))
        + nav_entry("Two", "../text/two.xhtml"),
        "--toc-depth",
        "2",
    )

    assert files.keys() == {"001.md", "source.yaml"}
    assert files["001.md"] == (
        "![Part One](OEBPS/text/1.png)\n\n# Seeds\n\n![Part Two](OEBPS/text/2.png)\n"
    )


@pytest.mark.parametrize(
    ("image", "expected"),
    [
        (
            '<img src="../images/a%20b.png" alt="Ink"/>',
            "![Ink](OEBPS/images/a%20b.png)",
        ),
        ('<img src="1.png"/>', "![](OEBPS/text/1.png)"),
        ('<img src="図(1).png" alt=""/>', "![](OEBPS/text/図%281%29.png)"),
        ('<img src="https://example.com/1.png"/>', "![](https://example.com/1.png)"),
        (
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'xmlns:xlink="http://www.w3.org/1999/xlink">'
            '<image width="9" xlink:href="1.png"><title>Ink</title></image></svg>',
            "![](OEBPS/text/1.png)Ink",
        ),
    ],
    ids=["other folder", "no text", "signs", "outside the book", "inside SVG"],
)
def test_image_becomes_its_path_in_the_epub(
    host: Host, exogram: Path, image: str, expected: str
) -> None:
    files = add_book(host, {"a.xhtml": f"<h1>A</h1><p>{image}</p>"}, ONE_CHAPTER)

    assert files.keys() == {"001.md", "source.yaml"}
    assert files["001.md"] == f"# A\n\n{expected}\n"


NOTE_TYPE = 'xmlns:epub="http://www.idpf.org/2007/ops" epub:type'


def test_footnote_in_another_chapter_file_becomes_a_link(
    host: Host, exogram: Path
) -> None:
    reference = (
        '<sup><a {type}="noteref" id="r{n}" href="notes.xhtml#n{n}">{n}</a></sup>'
    )
    files = add_book(
        host,
        {
            "a.xhtml": f"<h1>A</h1><p>Ink{reference.format(type=NOTE_TYPE, n=1)}.</p>",
            # The last chapter and the notes, which have no entry, are in one file.
            "b.xhtml": f"<h1>B</h1><p>Soot{reference.format(type=NOTE_TYPE, n=2)}.</p>",
            "notes.xhtml": f'<section {NOTE_TYPE}="endnotes"><h2>Notes</h2><ol>'
            f'<li id="n1" {NOTE_TYPE}="endnote"><p><a href="a.xhtml#r1">1</a> Black.</p>'
            f'</li><li id="n2" {NOTE_TYPE}="endnote"><p><a href="b.xhtml#r2">2</a> Dry.'
            "</p></li></ol></section>",
        },
        ONE_CHAPTER + nav_entry("B", "../text/b.xhtml"),
    )

    assert files["001.md"] == '# A\n\nInk<sup><a href="002.md">1</a></sup>.\n'
    assert files["002.md"] == (
        "# B\n\nSoot[^1].\n\n## Notes\n\n1. [1](001.md) Black.\n\n[^1]: Dry.\n"
    )


def test_links_lead_to_the_chapter_file_with_their_target(
    host: Host, exogram: Path
) -> None:
    links = {
        "b.xhtml": "file",
        "b.xhtml#two": "place",
        "b%2Exhtml#name": "name",
        "b.xhtml#end": "before a cut",
        "b.xhtml#last": "end of a paragraph",
        "#here": "same file",
        "": "empty",
        "b.xhtml#lost": "lost",
        "lost.xhtml": "no file",
        "https://example.com/#two": "outside",
    }
    files = add_book(
        host,
        {
            "a.xhtml": '<h1 id="here">A</h1>'
            + "".join(
                f'<p><a href="{href}">{text}</a></p>' for href, text in links.items()
            ),
            "b.xhtml": '<section><h1>B</h1><p>x <a name="name"></a>y<i id="last"></i></p><a id="end"></a>'
            '<h1 id="two">C</h1><p>z</p></section>',
        },
        ONE_CHAPTER
        + nav_entry("B", "../text/b.xhtml")
        + nav_entry("C", "../text/b.xhtml#two"),
    )

    assert files["001.md"].split("\n\n")[1:] == [
        "[file](002.md)",
        "[place](003.md)",
        "[name](002.md)",
        "[before a cut](003.md)",
        "[end of a paragraph](002.md)",
        "same file",
        "empty",
        "lost",
        "no file",
        "[outside](https://example.com/#two)\n",
    ]


def test_entry_with_only_an_image_leaves_the_next_entry_its_heading(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {"a.xhtml": '<p><img src="1.png" alt="One"/></p><p id="s">Soil</p><p>x</p>'},
        nav_entry("One", "../text/a.xhtml", nav_entry("Soil", "../text/a.xhtml#s")),
        "--toc-depth",
        "1",
    )

    assert files["001.md"] == "![One](OEBPS/text/1.png)\n\n## Soil\n\nx\n"


def test_ornament_before_the_title_does_not_take_the_heading(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {"a.xhtml": '<p><img src="1.png" alt=""/></p><p>Seeds</p><p>x</p>'},
        ONE_CHAPTER,
    )

    assert files["001.md"] == "![](OEBPS/text/1.png)\n\n# Seeds\n\nx\n"


def test_heading_inside_a_layout_table_loses_no_text(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {
            "a.xhtml": "<p>One</p><table><tr><td>The end.<br/>"
            '<p id="s">Two</p>Begins.</td></tr></table>'
        },
        ONE_CHAPTER + nav_entry("Two", "../text/a.xhtml#s"),
    )

    assert "The end." in files["001.md"]
    for text in ["Two", "Begins."]:
        assert text not in files["001.md"]
        assert files["002.md"].count(text) == 1


@pytest.mark.parametrize("toc_depth", ["-1", "0", "4"])
def test_level_that_does_not_exist_is_refused(
    host: Host, exogram: Path, toc_depth: str
) -> None:
    epub = build_epub(host.home / "b.epub", PARTS_BODIES, nav=PARTS_NAV)

    result = host.run(
        "source", "add", str(epub), "--id", "book", "--toc-depth", toc_depth
    )

    assert_refused(result, exogram)
    assert f"no level {toc_depth}" in result.stderr
    assert "--toc-depth" in result.stderr
    assert "from 1 to 3" in result.stderr


def test_level_below_the_only_one_is_refused(host: Host, exogram: Path) -> None:
    epub = build_epub(host.home / "b.epub", {"a.xhtml": "<p>A.</p>"}, nav=ONE_CHAPTER)

    result = host.run("source", "add", str(epub), "--id", "book", "--toc-depth", "2")

    assert_refused(result, exogram)
    assert "no level 2" in result.stderr
    assert "leave it out" in result.stderr


def test_book_without_headings_gets_them_from_the_table_of_contents(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {
            "front.xhtml": "<p>For the moths.</p>",
            "part.xhtml": "<p>\u00a0</p><p><b>Part One</b></p><p>On paper.</p>",
            "a.xhtml": '<p id="a">Seeds</p><p>Fold.</p>'
            '<a id="soil"></a><div>Soil</div><p>Ink.</p>',
            "b.xhtml": "<p>Water</p><p>Pour.</p>",
        },
        nav_entry(
            "Part One",
            "../text/part.xhtml",
            nav_entry(
                "Seeds", "../text/a.xhtml#a", nav_entry("Soil", "../text/a.xhtml#soil")
            )
            + nav_entry("Water", "../text/b.xhtml"),
        ),
        "--toc-depth",
        "2",
    )

    assert files["000.md"] == "For the moths.\n"
    assert files["001.md"].strip() == "# **Part One**\n\nOn paper."
    assert files["002.md"] == "## Seeds\n\nFold.\n\n### Soil\n\nInk.\n"
    assert files["003.md"] == "## Water\n\nPour.\n"


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param(
            '<p>The end. <b id="s">Two</b> begins.</p><p>x</p>',
            "The end. **Two** begins.\n\nx\n",
            id="entry in the middle of a paragraph",
        ),
        pytest.param(
            '<p>The end.<a id="s"></a></p><p>Two</p><p>x</p>',
            "The end.\n\n## Two\n\nx\n",
            id="anchor at the end of the paragraph before",
        ),
        pytest.param(
            '<p>y</p><div id="s"><div><span>T</span>wo</div><p>x</p></div>',
            "y\n\n## Two\n\nx\n",
            id="nested block",
        ),
        pytest.param(
            '<p>y</p><div id="s">Two<p>x</p></div>',
            "y\n\n## Two\n\nx\n",
            id="text directly before a block",
        ),
        pytest.param(
            '<ul><li id="s">Two</li></ul><p>x</p>',
            "* ## Two\n\nx\n",
            id="list item",
        ),
        pytest.param(
            '<pre id="s">a = 1</pre><p>x</p>',
            "```\na = 1\n```\n\nx\n",
            id="preformatted text",
        ),
    ],
)
def test_heading_of_an_entry_below_the_chapters(
    host: Host, exogram: Path, body: str, expected: str
) -> None:
    files = add_book(
        host,
        {"a.xhtml": f"<p>One</p>{body}"},
        nav_entry("One", "../text/a.xhtml", nav_entry("Two", "../text/a.xhtml#s")),
        "--toc-depth",
        "1",
    )

    assert files["001.md"] == f"# One\n\n{expected}"


def test_chapter_cut_out_of_a_paragraph_gets_a_heading(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {"a.xhtml": '<p>One</p><p>The end. <b id="two">Two</b></p><p>x</p>'},
        ONE_CHAPTER + nav_entry("Two", "../text/a.xhtml#two"),
    )

    assert files["001.md"] == "# One\n\nThe end.\n"
    assert files["002.md"] == "# **Two**\n\nx\n"


@pytest.mark.parametrize("toc_depth", ["1", "2"])
def test_block_shared_by_two_entries_is_the_heading_of_the_chapter(
    host: Host, exogram: Path, toc_depth: str
) -> None:
    files = add_book(
        host,
        {"a.xhtml": "<p>Seeds</p><p>Fold.</p>"},
        nav_entry("Outer", "../text/a.xhtml", nav_entry("Inner", "../text/a.xhtml")),
        "--toc-depth",
        toc_depth,
    )

    assert files["001.md"] == f"{'#' * int(toc_depth)} Seeds\n\nFold.\n"


def test_book_with_a_heading_gets_no_others(host: Host, exogram: Path) -> None:
    files = add_book(
        host,
        {"a.xhtml": "<p>One</p>", "b.xhtml": "<p>Two</p><h4>Real</h4>"},
        ONE_CHAPTER + nav_entry("B", "../text/b.xhtml"),
    )

    assert files["001.md"] == "One\n"
    assert files["002.md"] == "Two\n\n#### Real\n"


def test_encoded_number_sign_belongs_to_the_file_name(
    host: Host, exogram: Path
) -> None:
    files = add_book(
        host,
        {"a#1.xhtml": '<p>Before.</p><h1 id="s">After</h1>'},
        nav_entry("A", "../text/a%231.xhtml#s"),
    )

    assert files["000.md"] == "Before.\n"
    assert files["001.md"] == "# After\n"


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
        ("<b><i><h2>Paper</h2></i></b>", "## ***Paper***\n"),
        ("<b><p>one</p><p>two</p></b>", "**one**\n\n**two**\n"),
        ("<h6>Deep</h6><p>紙の庭。</p>", "###### Deep\n\n紙の庭。\n"),
    ],
)
def test_text_is_neither_lost_nor_added(
    host: Host, exogram: Path, body: str, markdown: str
) -> None:
    files = add_book(
        host,
        {"a.xhtml": body, "end.xhtml": HEADING_BODY},
        ONE_CHAPTER + HEADING_ENTRY,
    )

    assert files["001.md"] == markdown


def test_file_in_utf_16_is_read(host: Host, exogram: Path) -> None:
    document = (
        '<?xml version="1.0" encoding="UTF-16"?>'
        '<html xmlns="http://www.w3.org/1999/xhtml"><head/>'
        "<body><h1>紙&nbsp;庭</h1></body></html>"
    )

    files = add_book(
        host,
        {"a.xhtml": document.encode("utf-16")},
        ONE_CHAPTER,
    )

    assert files["001.md"] == "# 紙\u00a0庭\n"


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
    add_book(host, {"a.xhtml": "<h1>Old</h1>"}, ONE_CHAPTER)
    directory = exogram / "texts" / "book"
    epub = build_epub(host.home / "b.epub", {"a.xhtml": "<p>New.</p>"}, nav=ONE_CHAPTER)

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert str(directory) in result.stderr
    assert "Traceback" not in result.stderr
    assert (directory / "001.md").read_text(encoding="utf-8") == "# Old\n"


@pytest.mark.parametrize(
    ("book", "reason"),
    [
        ({"nav": nav_entry("Part", "../text/a.xhtml", ONE_CHAPTER)}, "--toc-depth"),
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


def test_text_changed_by_the_conversion_stops_the_command(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "b.epub",
        # A heading in Markdown is one line, so it cannot hold lines of code.
        {"a.xhtml": "<p>Fold.</p>", "b.xhtml": "<h1><pre>if x:\n    y()</pre></h1>"},
        nav=ONE_CHAPTER + nav_entry("B", "../text/b.xhtml"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert_refused(result, exogram)
    assert not (host.home / "xdg-data").exists()
    assert str(epub) in result.stderr
    assert "OEBPS/text/b.xhtml" in result.stderr
    assert r"\nif x:\n    y()" in result.stderr
    assert "002.md" in result.stderr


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
