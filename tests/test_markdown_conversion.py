"""Tests of the conversion of chapter files to Markdown."""

import pytest
from lxml import etree

from exocampus.source.chapters import ChapterFile
from exocampus.source.markdown_conversion import convert_to_markdown


def convert(body: str) -> str:
    """Return the Markdown of a chapter file with `body`, without the last newline."""
    text = etree.fromstring(f'<body xmlns="http://www.w3.org/1999/xhtml">{body}</body>')
    markdown = convert_to_markdown([ChapterFile("001.md", "One", text)])["001.md"]
    assert markdown.endswith("\n")
    return markdown[:-1]


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        pytest.param(
            "<pre>\nif x:\n\n    <b>y</b> = 1\n</pre>",
            "```\nif x:\n\n    y = 1\n```",
            id="blank line and indentation before a tag",
        ),
        pytest.param(
            "<pre><code>  a * b_c &lt; d\n\te</code></pre>",
            "```\n  a * b_c < d\n\te\n```",
            id="indented first line, signs and tab",
        ),
        pytest.param(
            "<pre>a<br/>  b<br/><br/>c</pre>", "```\na\n  b\n\nc\n```", id="br"
        ),
        pytest.param(
            "<pre><div>a</div><div>  <i>b</i></div>\n<div>c</div><i>d</i></pre>",
            "```\na\n  b\nc\nd\n```",
            id="a block for each line",
        ),
        pytest.param("<pre>a\n```\nb</pre>", "````\na\n```\nb\n````", id="fence"),
        pytest.param("<p>a</p><pre> \n</pre><p>b</p>", "a\n\nb", id="empty"),
        pytest.param("a<pre>b</pre>c", "a\n\n```\nb\n```\n\nc", id="between text"),
        pytest.param(
            "<ul><li>a<pre>b\n\n  c</pre></li></ul>",
            "* a\n\n  ```\n  b\n\n    c\n  ```",
            id="in a list",
        ),
        pytest.param(
            "<pre>new()\n\n  <s>old(a &lt; b)</s>\n</pre>",
            "<pre>new()\n\n  <s>old(a &lt; b)</s></pre>",
            id="struck code",
        ),
        pytest.param(
            '<pre class="x">2<sup>10</sup></pre>',
            "<pre>2<sup>10</sup></pre>",
            id="superscript in code",
        ),
        pytest.param("<p>a<code> b\n- *c </code>d</p>", "a `b - *c` d", id="inline"),
        pytest.param("<p><tt>a</tt> <code>`b`</code></p>", "`a` `` `b` ``", id="tt"),
        pytest.param(
            "<p><code>a &lt; *b<br/>\u00a0c</code></p>",
            "<code>a \\< \\*b<br>\u00a0c</code>",
            id="lines of inline code",
        ),
        pytest.param(
            "<p><code><s>a</s> b<sub>1</sub></code></p>",
            "<code><s>a</s> b<sub>1</sub></code>",
            id="markup in inline code",
        ),
        pytest.param(
            "<p><code>a</code><code>b</code></p>", "`a`<!-- -->`b`", id="side by side"
        ),
        pytest.param("<p><s>a <code>b</code></s></p>", "~~a `b`~~", id="struck inline"),
    ],
)
def test_code(body: str, markdown: str) -> None:
    assert convert(body) == markdown


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        ("<p><b>a</b> <strong>b</strong> <i>c</i> <em>d</em></p>",
         "**a** **b** *c* *d*"),
        ("<p><cite>a</cite> <var>b</var> <dfn>c</dfn></p>", "*a* *b* *c*"),
        ("<p><b><i>a</i> b</b> <s><b>c</b></s></p>", "***a* b** ~~**c**~~"),
        ("<p><b>a <strong>b</strong></b></p>", "**a b**"),
        ("<p>a<b>b</b>c, これは<b>重要</b>です</p>",
         "a**b**c, これは**重要**です"),
        # Where the signs would be read as text.
        ("<p>a<b>.x.</b>b</p>", "a<strong>.x.</strong>b"),
        ("<p>これは<b>「重要」</b>です</p>", "これは<strong>「重要」</strong>です"),
        ("<p>これは<i>「重要」</i>です</p>", "これは<em>「重要」</em>です"),
        ("<p>これは<s>「重要」</s>です</p>", "これは<s>「重要」</s>です"),
        ("<p>a<s><b>b</b></s></p>", "a<s>**b**</s>"),
        ("<p><b>a</b><b>b</b></p>", "**a**<strong>b</strong>"),
        ("<p><b>a</b><i>b</i></p>", "**a**<em>b</em>"),
        # Space and line breaks at the edges move outside.
        ("<p>a<b> b\n</b>c<i>\nd</i></p>", "a **b**\nc\n*d*"),
        ("<p>a<b><br/>b<br/></b>c</p>", "a  \n**b**  \nc"),
        ("<p>a<b>b<br/>\n<br/>c</b></p>", "a**b<br><br>c**"),
        ("<p>a<br/>\nb</p>", "a  \nb"),
        ("<p><b>a<i>b</i>c</b></p>", "**a<em>b</em>c**"),
        ("<p>a<b>\u3000b</b></p>", "a\u3000**b**"),
        ("<p>a<b> </b>b</p>", "a b"),
        # A mark around blocks is a mark around the text of each.
        ("<b><p>a</p><p>b</p></b>", "**a**\n\n**b**"),
        ("<b>a<i><h2>b</h2></i></b>", "**a**\n\n## ***b***"),
        ("<s><ul><li>a</li></ul></s>", "* ~~a~~"),
        # Text that is split between tags stays text.
        ("<p><span>1</span>. a</p>", "1\\. a"),
    ],
)  # fmt: skip
def test_text_decoration(body: str, markdown: str) -> None:
    assert convert(body) == markdown


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        ("<p>x<sup>2</sup> H<sub>2</sub>O</p>", "x<sup>2</sup> H<sub>2</sub>O"),
        ("<p>\n<ruby class='r'>\n紙<rp>(</rp><rt>かみ</rt><rp>)</rp></ruby></p>",
         "<ruby> 紙<rp>(</rp><rt>かみ</rt><rp>)</rp></ruby>"),
        ('<p>a <math xmlns="http://www.w3.org/1998/Math/MathML" display="block">\n'
         '<mi mathvariant="bold">x</mi><mo>*</mo><mn>2</mn></math></p>',
         'a <math display="block"> <mi mathvariant="bold">x</mi><mo>\\*</mo>'
         "<mn>2</mn></math>"),
        ("<p>a<sup> </sup>b</p>", "a b"),
        ("<ins><p>a</p><p>b</p></ins>", "<ins>a</ins>\n\n<ins>b</ins>"),
        ("<p><u>a</u> <ins>b</ins> <mark>c</mark></p>",
         "<u>a</u> <ins>b</ins> <mark>c</mark>"),
        ("<p>a<b>x<sup>2</sup></b>.</p>", "a**x<sup>2</sup>**."),
        ('<ol start="3"><li>a</li></ol>', "3. a"),
        ('<ol type="a"><li>a</li><li>b</li></ol>',
         '<ol type="a">\n<li>a</li>\n<li>b</li>\n</ol>'),
        ('<ol><li value="7">a</li></ol>', '<ol>\n<li value="7">a</li>\n</ol>'),
        ("<dl><dt>a</dt><dd><p>b</p><p>c &amp; d</p></dd></dl>",
         "<dl>\n<dt>a</dt>\n<dd>\n<p>b</p>\n<p>c &amp; d</p></dd>\n</dl>"),
    ],
)  # fmt: skip
def test_structure_that_markdown_lacks_stays_html(body: str, markdown: str) -> None:
    assert convert(body) == markdown


@pytest.mark.parametrize(
    ("body", "markdown"),
    [
        pytest.param(
            "<table><thead><tr><th>a</th><th>b</th></tr></thead>"
            "<tbody><tr><td><p>c</p></td><td><b>d</b> <s>e</s></td></tr></tbody></table>",
            "| a | b |\n| --- | --- |\n| c | **d** ~~e~~ |",
            id="simple",
        ),
        pytest.param(
            "<table><tr><td>a</td><td>b</td></tr></table>",
            "|  |  |\n| --- | --- |\n| a | b |",
            id="without a header",
        ),
        pytest.param(
            "<table><tr><th>a</th></tr><tr><td>b</td><td>c</td></tr></table>",
            "| a |  |\n| --- | --- |\n| b | c |",
            id="rows of different lengths",
        ),
        pytest.param(
            "<table><thead><tr><td>a</td><td>b</td></tr></thead>"
            "<tr><td>c</td><td>d</td></tr></table>",
            "| a | b |\n| --- | --- |\n| c | d |",
            id="rows beside the head",
        ),
        pytest.param(
            "<p>x</p><table><caption>Table 1</caption>"
            "<tr><th>a</th><th>b</th></tr></table><p>y</p>",
            "x\n\nTable 1\n\n| a | b |\n| --- | --- |\n\ny",
            id="caption",
        ),
        pytest.param(
            "<table><tr><th>a|b</th><th><code>c|d</code></th></tr>"
            "<tr><td>e<br/>f\ng<br/></td><td>x<sup>2</sup></td></tr></table>",
            "| a\\|b | `c\\|d` |\n| --- | --- |\n| e<br>f g | x<sup>2</sup> |",
            id="pipes and line breaks",
        ),
        pytest.param(
            '<table><tr><th>a</th><th><img src="a|b.png" alt="c"/></th></tr></table>',
            "| a | ![c](a\\|b.png) |\n| --- | --- |",
            id="image",
        ),
        pytest.param(
            '<table class="t"><tr><td class="c" colspan="2">a</td></tr>'
            "<tr><td>b</td><td><i>c</i></td></tr></table>",
            '<table>\n<tr>\n<td colspan="2">a</td>\n</tr>\n'
            "<tr>\n<td>b</td>\n<td><i>c</i></td>\n</tr>\n</table>",
            id="merged cells",
        ),
        pytest.param(
            "<table><tr><td>a *</td><td>x:<pre>\nif b:\n\n    <b>c</b>\n</pre></td>"
            "</tr></table>",
            "<table>\n<tr>\n<td>a *</td>\n"
            "<td>x:\n<pre>if b:&#10;&#10;    <b>c</b></pre></td>\n</tr>\n</table>",
            id="code block",
        ),
        pytest.param(
            "<table><tr><td>a</td><td><p>b</p><p>c</p></td></tr></table>",
            "<table>\n<tr>\n<td>a</td>\n<td>\n<p>b</p>\n<p>c</p></td>\n</tr>\n</table>",
            id="several paragraphs",
        ),
        pytest.param(
            "<table><tr><td>a</td><td>b<p>c</p></td></tr></table>",
            "<table>\n<tr>\n<td>a</td>\n<td>b\n<p>c</p></td>\n</tr>\n</table>",
            id="text and a paragraph",
        ),
        pytest.param(
            "<table><tr><td>a</td><td><ul><li>b</li></ul></td></tr></table>",
            "<table>\n<tr>\n<td>a</td>\n<td>\n<ul>\n<li>b</li>\n</ul></td>\n</tr>\n"
            "</table>",
            id="list",
        ),
        pytest.param(
            "<table><tr><td>a</td><td><p>b</p><p> </p></td></tr></table>",
            "|  |  |\n| --- | --- |\n| a | b |",
            id="empty paragraph",
        ),
    ],
)
def test_table(body: str, markdown: str) -> None:
    assert convert(body) == markdown
