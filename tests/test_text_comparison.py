"""Tests of the comparison between the text of a book and its Markdown."""

from pathlib import Path

import pytest
from epub_builder import build_epub, nav_entry

from exocampus.source.epub import read_epub
from exocampus.source.text_comparison import (
    TextDifference,
    TextPlace,
    find_text_difference,
)


def compare(
    directory: Path, bodies: dict[str, str | bytes], *markdown: str
) -> TextDifference | None:
    """Compare a book with the Markdown of `001.md`, `002.md` and so on."""
    name = next(iter(bodies))
    epub = build_epub(
        directory / "book.epub", bodies, nav=nav_entry("A", f"../text/{name}")
    )
    files = {f"{number:03}.md": text for number, text in enumerate(markdown, 1)}
    return find_text_difference(read_epub(epub), files)


def test_missing_sentence_is_shown_with_its_surroundings(tmp_path: Path) -> None:
    difference = compare(
        tmp_path,
        {
            "a.xhtml": "<h1>Seeds</h1><p>Fold the paper.</p>",
            "b.xhtml": "<p>Cut it. Pour slowly.</p>",
        },
        "# Seeds\n\nFold the paper.\n",
        "Pour slowly.\n",
    )

    assert difference is not None
    assert difference.epub.file == "OEBPS/text/b.xhtml"
    assert "Fold the paper. Cut it. Pour" in difference.epub.text
    assert difference.markdown.file == "002.md"
    assert "Fold the paper. Pour slowly." in difference.markdown.text


def test_text_that_the_book_does_not_contain_is_shown(tmp_path: Path) -> None:
    difference = compare(
        tmp_path, {"a.xhtml": "<p>Fold.</p>"}, "Fold.\n", "Printed nowhere.\n"
    )

    assert difference is not None
    assert difference.epub.file == "OEBPS/text/a.xhtml"
    assert difference.epub.text == "Fold."
    assert difference.markdown.file == "002.md"
    assert difference.markdown.text == "Fold. Printed nowhere."


def test_markdown_without_any_text_is_a_difference(tmp_path: Path) -> None:
    difference = compare(tmp_path, {"a.xhtml": "<p>Fold.</p>"})

    assert difference == TextDifference(
        TextPlace("OEBPS/text/a.xhtml", "Fold."), TextPlace("", "")
    )


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        pytest.param("<h1>Ink</h1><p>Dry.</p>", "# Ink\n\nDry.\n", id="blocks"),
        pytest.param("<p>one\n  two<br/>three</p>", "one two  \nthree\n", id="lines"),
        pytest.param("<p>a\u00a0b\u3000c</p>", "a b c\n", id="wide spaces"),
        pytest.param("<p>a <b>b</b> <s>c</s></p>", "a **b** ~~c~~\n", id="emphasis"),
        pytest.param("<p>a <b>b</b></p>", "a b\n", id="lost emphasis"),
        pytest.param("<p>1 &lt; 2 *</p>", "1 \\< 2 \\*\n", id="escapes"),
        pytest.param("<ol><li>a</li><li>b</li></ol>", "1. a\n2. b\n", id="list"),
        pytest.param("<p>a <code>b  c</code></p>", "a `b c`\n", id="inline code"),
        pytest.param(
            "<table><tr><th>a</th></tr><tr><td>b|</td></tr></table>",
            "| a |\n| --- |\n| b\\| |\n",
            id="table",
        ),
        pytest.param(
            "<table><tr><td><p>a</p><p>b &amp; c</p></td></tr></table>",
            "<table><tr><td><p>a</p><p>b &amp; c</p></td></tr></table>\n",
            id="table kept as HTML",
        ),
        pytest.param(
            "<p>x<sup>2</sup> <ruby>紙<rt>かみ</rt></ruby></p>",
            "x<sup>2</sup> <ruby>紙<rt>かみ</rt></ruby>\n",
            id="inline HTML",
        ),
        pytest.param(
            '<p><a href="https://example.com/a%20b">https://example.com/a%20b</a></p>',
            "<https://example.com/a%20b>\n",
            id="address with an encoded space",
        ),
        pytest.param(
            '<p><a href="file:///a">b</a></p>', "[b](file:///a)\n", id="local link"
        ),
        pytest.param(
            '<p><img src="a.png" alt="A moth"/>b</p>',
            "![](a.png)b\n",
            id="alternative text",
        ),
        pytest.param("<script>x()</script><p>a</p>", "a\n", id="script"),
        pytest.param(
            "<p>a&nbsp;b&mdash;c<!-- x --><![CDATA[&nbsp;]]></p>",
            "a b—c\\&nbsp;\n",
            id="entities",
        ),
    ],
)
def test_difference_in_whitespace_or_markup_is_accepted(
    tmp_path: Path, body: str, markdown: str
) -> None:
    assert compare(tmp_path, {"a.xhtml": body}, markdown) is None


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        pytest.param("<p>a &lt;T&gt; b</p>", "a <T> b\n", id="text read as a tag"),
        pytest.param("<p>He said <q>go</q>.</p>", 'He said "go".\n', id="added quotes"),
        pytest.param("<p>Cafe\u0301</p>", "Café\n", id="Unicode normalization"),
        pytest.param("<p>one</p><p>two</p>", "two\n\none\n", id="order"),
    ],
)
def test_changed_text_is_detected(tmp_path: Path, body: str, markdown: str) -> None:
    assert compare(tmp_path, {"a.xhtml": body}, markdown) is not None


@pytest.mark.parametrize(
    ("declaration", "encoding"),
    [
        ('<?xml version="1.0" encoding="UTF-16"?>', "utf-16"),
        ('<?xml version="1.0" encoding="Shift_JIS"?>', "shift_jis"),
        ('<?xml version="1.0" standalone="yes"?>', "utf-8-sig"),
        ("", "utf-8"),
        (
            '<?xml version="1.0"?>\n<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
            '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">',
            "utf-8",
        ),
    ],
)
def test_every_kind_of_file_is_read(
    tmp_path: Path, declaration: str, encoding: str
) -> None:
    document = (
        f'{declaration}<html xmlns="http://www.w3.org/1999/xhtml"><head/>'
        "<body><p>紙&nbsp;庭</p></body></html>"
    )

    assert compare(tmp_path, {"a.xhtml": document.encode(encoding)}, "紙 庭\n") is None


CODE = "<pre>\nif x:\n\n    y = <b>1</b>\n</pre>"


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        (CODE, "```\nif x:\n\n    y = 1\n```\n"),
        (CODE, "    if x:\n\n        y = 1\n"),
        ("<pre>  a\n\n</pre>", "```\n  a\n```\n"),
        ("<pre>a<br/>  b</pre>", "```\na  \n  b\n```\n"),
        ("<pre>\n</pre><p>a</p>", "a\n"),
        ("<pre><div>a</div><div>  b</div>c</pre>", "```\na\n  b\nc\n```\n"),
        ("<pre><div>a</div>\n<div>  b</div>\nc</pre>", "```\na\n  b\nc\n```\n"),
        ("<pre><div>a</div><b>  b</b></pre>", "```\na\n  b\n```\n"),
        (
            f"<table><tr><td>{CODE}</td><td>a</td></tr></table>",
            "<table><tr><td><pre>if x:&#10;&#10;    y = <b>1</b></pre></td>"
            "<td>a</td></tr></table>\n",
        ),
        (CODE, "<pre>if x:\n\n    y = <b>1</b></pre>\n"),
    ],
    ids=[
        "fence",
        "indented",
        "first line",
        "line break tag",
        "empty",
        "blocks",
        "blocks on lines of their own",
        "block before a tag",
        "in an HTML table",
        "HTML",
    ],
)
def test_code_with_its_lines_and_indentation_is_accepted(
    tmp_path: Path, body: str, markdown: str
) -> None:
    assert compare(tmp_path, {"a.xhtml": body}, markdown) is None


@pytest.mark.parametrize(
    "markdown",
    [
        pytest.param("```\nif x: y = 1\n```\n", id="joined lines"),
        pytest.param("```\nif x:\n    y = 1\n```\n", id="lost blank line"),
        pytest.param("```\nif x:\n\ny = 1\n```\n", id="lost indentation"),
        pytest.param("```\nif x:\n\n\ty = 1\n```\n", id="tab"),
        pytest.param("```\n  if x:\n\n    y = 1\n```\n", id="indented first line"),
        pytest.param("```\nif x:\n\n    y =1\n```\n", id="lost space"),
        pytest.param("if x:\n\ny = 1\n", id="paragraphs"),
    ],
)
def test_change_in_code_is_detected(tmp_path: Path, markdown: str) -> None:
    assert compare(tmp_path, {"a.xhtml": CODE}, markdown) is not None


def test_lost_indentation_is_visible_in_the_difference(tmp_path: Path) -> None:
    difference = compare(
        tmp_path,
        {"a.xhtml": "<p>Run this:</p><pre>if x:\n    y()</pre>"},
        "Run this:\n\n```\nif x:\ny()\n```\n",
    )

    assert difference is not None
    assert r"Run this: \nif x:\n    y()" in difference.epub.text
    assert r"Run this: \nif x:\ny()" in difference.markdown.text


NOTE = (
    '<p>Ink<a epub:type="noteref" href="#n">{number}</a> 10 dries.</p>'
    '<aside epub:type="footnote" id="n"><p>{back}Or soot, says <i>Moth</i>.</p></aside>'
)


@pytest.mark.parametrize(
    "number", ["1", "[1]", "*", "a", "注1", "Note 12", "¹²", "①", "iv", "1, 2"]
)
@pytest.mark.parametrize(
    "back",
    [
        "",
        '<a href="#r">1.</a> ',
        '<a href="#r">↩</a> ',
        '<a role="doc-backlink" href="#r">Back to the text</a> ',
    ],
    ids=["none", "number", "arrow", "words"],
)
def test_changed_notation_of_a_footnote_is_accepted(
    tmp_path: Path, number: str, back: str
) -> None:
    body = NOTE.format(number=number, back=back)
    bodies: dict[str, str | bytes] = {"a.xhtml": with_epub_types(body)}

    for markdown in [
        ["Ink[^1] 10 dries.\n\n[^1]: Or soot, says *Moth*.\n"],
        [f"Ink[{number}](002.md) 10 dries.\n", "Or soot, says *Moth*.\n"],
    ]:
        assert compare(tmp_path, bodies, *markdown) is None


@pytest.mark.parametrize(
    "markdown",
    [
        pytest.param("Ink[^1] 10 dries.\n", id="lost footnote"),
        pytest.param("Ink[^1] 10 dries.\n\n[^1]: Or soot.\n", id="lost words"),
        pytest.param(
            "Ink[^1] 0 dries.\n\n[^1]: Or soot, says Moth.\n", id="lost digit"
        ),
        pytest.param("Ink[^1] 10 dries.\n\nOr soot, says Moth.\n", id="no footnote"),
    ],
)
def test_lost_text_near_a_footnote_is_detected(tmp_path: Path, markdown: str) -> None:
    body = with_epub_types(NOTE.format(number="1", back=""))

    assert compare(tmp_path, {"a.xhtml": body}, markdown) is not None


@pytest.mark.parametrize("text", ["moth", "Windows 11", "B2B", "紙", "ill"])
def test_lost_words_that_open_a_note_are_detected(tmp_path: Path, text: str) -> None:
    body = f'<p>A <a epub:type="noteref" href="#n">{text}</a> flies.</p>'

    assert compare(tmp_path, {"a.xhtml": with_epub_types(body)}, "A flies.\n")


@pytest.mark.parametrize(
    "body",
    [
        '<p>A <a href="#n">12</a> flies.</p>',
        '<p epub:type="footnote">A <a href="#n">Figure 12</a> flies.</p>',
        '<p epub:type="footnote">A <a href="https://e.com/#n">12</a> flies.</p>',
    ],
    ids=["outside notes", "words in a note", "link out of the book"],
)
def test_lost_text_of_an_ordinary_link_is_detected(tmp_path: Path, body: str) -> None:
    assert compare(tmp_path, {"a.xhtml": with_epub_types(body)}, "A flies.\n")


def with_epub_types(body: str) -> bytes:
    """Return a whole file with `body`, in which `epub:type` can be used."""
    return (
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        f'xmlns:epub="http://www.idpf.org/2007/ops"><body>{body}</body></html>'
    ).encode()
