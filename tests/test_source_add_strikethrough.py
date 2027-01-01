"""Tests of the strikethrough that `exocampus source add` reads from CSS."""

from pathlib import Path

import pytest
from conftest import Host
from epub_builder import build_epub, nav_entry

LINK = '<link rel="stylesheet" href="../css/a.css"/>'
BAD = '<p class="bad">Cut.</p>'


def add_styled_text(
    host: Host, head: str, body: str, stylesheets: dict[str, str] | None = None
) -> str:
    """Add a book with one file, whose `<head>` holds `head`, and return its text."""
    document = (
        '<html xmlns="http://www.w3.org/1999/xhtml">'
        f"<head>{head}</head><body>{body}<h1>End</h1></body></html>"
    )
    epub = build_epub(
        host.home / "book.epub",
        {"a.xhtml": document.encode()},
        nav=nav_entry("A", "../text/a.xhtml"),
        stylesheets=stylesheets,
    )
    result = host.run("source", "add", str(epub), "--id", "book")
    assert result.stderr == ""
    assert result.returncode == 0
    file = host.home / "exogram" / "texts" / "book" / "001.md"
    return file.read_text(encoding="utf-8").removesuffix("\n\n# End\n")


@pytest.mark.parametrize(
    "head",
    [
        LINK,
        LINK.replace("stylesheet", "STYLESHEET"),
        "<style>.bad { text-decoration: line-through }</style>",
        '<style>@import "../css/a.css";</style>',
        '<style>@import url("../css/a.css") screen;</style>',
        "<style>@import url(../css/loop.css);</style>",
        "<style>@media screen, print { .bad { text-decoration: line-through } }</style>",
        "<style>@media not amzn-mobi { .bad { text-decoration: line-through } }"
        "</style>",
    ],
)
def test_strikethrough_is_read_from_every_kind_of_stylesheet(
    host: Host, exogram: Path, head: str
) -> None:
    stylesheets = {
        "a.css": ".bad { text-decoration: line-through }",
        "loop.css": '@import "loop.css"; @import "a.css";',
    }

    assert add_styled_text(host, head, BAD, stylesheets) == "~~Cut.~~"


@pytest.mark.parametrize(
    "head",
    [
        "",
        '<link rel="stylesheet" href="../css/missing.css"/>',
        '<link rel="stylesheet" href="https://example.com/a.css"/>',
        LINK.replace("stylesheet", "alternate stylesheet"),
        LINK.replace("<link", '<link media="print"'),
        LINK.replace("<link", '<link type="application/other"'),
        "<style>@media print { .bad { text-decoration: line-through } }</style>",
        "<style>.bad::before { text-decoration: line-through }</style>",
        "<style>.bad:hover { text-decoration: line-through }</style>",
    ],
)
def test_stylesheet_that_does_not_apply_is_ignored(
    host: Host, exogram: Path, head: str
) -> None:
    stylesheets = {"a.css": ".bad { text-decoration: line-through }"}

    assert add_styled_text(host, head, BAD, stylesheets) == "Cut."


@pytest.mark.parametrize(
    ("css", "body", "markdown"),
    [
        ("p { text-decoration-line: underline line-through }", BAD, "~~Cut.~~"),
        ("p { text-decoration: LINE-THROUGH 2px red }", BAD, "~~Cut.~~"),
        ("p { text-decoration: underline }", BAD, "Cut."),
        # A more specific rule wins, and then the later one.
        (".bad { text-decoration: line-through } p { text-decoration: none }",
         BAD, "~~Cut.~~"),
        ("p { text-decoration: line-through } .bad { text-decoration: none }",
         BAD, "Cut."),
        ("p { text-decoration: line-through } p { text-decoration: none }",
         BAD, "Cut."),
        ("p { text-decoration: line-through; text-decoration-line: none }",
         BAD, "Cut."),
        # A style attribute wins over rules, and !important over both.
        ("#x { text-decoration: line-through }",
         '<p id="x" style="text-decoration: none">Cut.</p>', "Cut."),
        ("", '<p style="text-decoration: line-through">Cut.</p>', "~~Cut.~~"),
        ("p { text-decoration: line-through !important }",
         '<p style="text-decoration: none">Cut.</p>', "~~Cut.~~"),
        # What a reader does not understand changes nothing.
        ("p { text-decoration: line-through } p { text-decoration: lin-through }",
         BAD, "~~Cut.~~"),
        ("p:unknown { text-decoration: none } p { text-decoration: line-through }",
         BAD, "~~Cut.~~"),
        # A line is drawn through everything inside the element.
        ("div { text-decoration: line-through } b { text-decoration: none }",
         "<div><p>Cut <b>it</b>.</p><p>Tear.</p></div>",
         "~~Cut **it**.~~\n\n~~Tear.~~"),
        ("p { text-decoration: line-through } s { text-decoration: inherit }",
         "<p>Cut <s>it</s>.</p>", "~~Cut it.~~"),
        ("p { text-decoration: inherit } div { text-decoration: none }",
         "<div><p>Cut.</p></div>", "Cut."),
        # The tags have a line that a declaration can remove.
        ("", "<p>a <s>b</s> <del>c</del> <strike>d</strike></p>",
         "a ~~b~~ ~~c~~ ~~d~~"),
        ("", "<del><p>a</p><p>b</p></del>", "~~a~~\n\n~~b~~"),
        ("del { text-decoration: none }", "<p>a <del>b</del></p>", "a b"),
        # Nothing else is read from CSS.
        ("p { font-weight: bold; font-style: italic; display: none }", BAD, "Cut."),
    ],
)  # fmt: skip
def test_declaration_with_precedence_decides(
    host: Host, exogram: Path, css: str, body: str, markdown: str
) -> None:
    assert add_styled_text(host, f"<style>{css}</style>", body) == markdown


def test_later_stylesheet_wins(host: Host, exogram: Path) -> None:
    head = f"<style>.bad {{ text-decoration: none }}</style>{LINK}"
    stylesheets = {"a.css": ".bad { text-decoration: line-through }"}

    assert add_styled_text(host, head, BAD, stylesheets) == "~~Cut.~~"


def test_struck_list_and_table_keep_their_form(host: Host, exogram: Path) -> None:
    body = (
        '<ul class="bad"><li>a</li><li>b</li></ul>'
        '<table class="bad"><tr><th>c</th><th>d</th></tr></table>'
    )
    css = "<style>.bad { text-decoration: line-through }</style>"

    assert add_styled_text(host, css, body) == (
        "* ~~a~~\n* ~~b~~\n\n| ~~c~~ | ~~d~~ |\n| --- | --- |"
    )


def test_heading_added_to_struck_text_keeps_the_line(
    host: Host, exogram: Path
) -> None:
    epub = build_epub(
        host.home / "book.epub",
        {"a.xhtml": '<div style="text-decoration: line-through">One<p>x</p></div>'},
        nav=nav_entry("A", "../text/a.xhtml"),
    )

    assert host.run("source", "add", str(epub), "--id", "book").returncode == 0
    assert (exogram / "texts" / "book" / "001.md").read_text(encoding="utf-8") == (
        "# ~~One~~\n\n~~x~~\n"
    )
