# EPUB Pitfalls

This file describes behaviour of EPUBs and of the libraries that loses text, stops on a good book, or reports a false difference, and how to work around it. What the tool must output is decided by your ticket and its parent spec.

When your ticket touches an item, cover it with a test, written as the Tests section of `coding-standards.md` describes.

The library behaviour was checked with lxml 6.2.1, beautifulsoup4 4.15.0, markdownify 1.2.4, markdown-it-py 4.4.0, tinycss2 1.5.1 and cssselect2 0.10.1. Check it again when you change a version.

## Reading the package

- **Named entities:** `lxml` stops at `&nbsp;`, `&mdash;` and every other named entity that XML does not predefine, even under an XHTML `DOCTYPE`. Replace them with numeric references before parsing. `recover=True` drops the character silently. Comparing the Markdown with the parsed EPUB does not reveal the loss, because the character is missing from both.
- **`DOCTYPE`:** XHTML and NCX files normally have one, so its presence is no reason to refuse a file.
- **Targets in the table of contents:** resolve a target against the folder of the file that contains it. Split off the fragment first and percent-decode afterwards: in `ch%231.xhtml#s1`, decoding first turns the `#` of the file name into the start of the fragment.
- **Named anchors:** a target can point to `<a name="...">` instead of an `id`. Look for both before you report a missing anchor.
- **Elements without children:** an `lxml` element that has text but no child elements is falsy. Test for a missing element with `is not None`.
- **Comments:** iterating over the children of an `lxml` element also yields comments, whose `tag` is not a string. The text after a comment is in the comment's `tail`. Skip the comment, but keep its `tail`.
- **Stylesheet links:** some books write `rel="STYLESHEET"`. Compare the value without regard to case.
- **Unknown selectors:** `cssselect2` raises `SelectorError` for a selector that it does not support, such as one with an unknown pseudo-class. Skip that rule and go on with the rest of the stylesheet.
- **Encryption:** `META-INF/encryption.xml` also lists obfuscated fonts, so its presence does not mean that the text is encrypted. Look at which files it lists.

## Dividing the text

- **Layout tables:** in some books the whole text of a chapter is inside a table, so a table-of-contents entry can point into the middle of one.
- **New parent elements:** `lxml` invents a prefix for an XHTML element created without a namespace map, and serializes it as `<html:body>`. An HTML parser then reads the tag names as `html:p` and `html:table`, and `markdownify` calls none of the overrides for them. Create the element with the `nsmap` of the original `body`.

## Converting to Markdown

- **Whitespace in code:** `BeautifulSoup(text, "xml")` shortens a text node in `<pre>` that holds only whitespace, which removes the indentation before a tag. Pass `preserve_whitespace_tags={"pre"}`.
- **Emphasis next to punctuation:** CommonMark does not read `a**.x.**b` or `これは**「重要」**です` as bold. Write `<strong>` or `<em>` where the Markdown form would not be read as emphasis.
- **Emphasis inside emphasis:** in `**a*b*c**` and similar text, Markdown can take a sign that should open the inner emphasis for one that closes the outer. Write the inner one as a tag when the sign stands between two letters or two punctuation characters.
- **Several `<br/>` in a row:** two line breaks in Markdown form a blank line, which ends the paragraph and any emphasis around it. So does one `<br/>` with a line break after it in the file.
- **Code next to code:** the backticks of `<code>a</code><code>b</code>` run together. Put an empty HTML comment between them.
- **Rows longer than the header:** a GitHub table drops the cells beyond its header row. Make the header as wide as the longest row.
- **Blank lines in HTML:** a blank line ends most HTML blocks in CommonMark, so code inside a table kept as HTML falls out of it. Write the line breaks in that code as `&#10;`.
- **Footnotes without a reference:** GitHub does not show a footnote when nothing in the same file refers to it. Write such a note as ordinary text.
- **Signs next to links and footnote references:** Markdown reads `![1](002.md)` as an image, `[^1](see)` as a link and `[^1]: text` at the start of a line as the body of a footnote. When the sign comes from the book, put a backslash before the `!`, the `(` or the `:`. The comparison does not notice a footnote number that is lost this way, because the number is optional there.
- **Code at the start of a footnote:** `markdown-it-py` takes one space of indentation from a fence that directly follows `[^1]: `. Start the fence on the next line, indented by four spaces.
- **Comparing BeautifulSoup tags:** `==`, `in` and `hash()` look at the whole content of a tag, so two equal notes count as one and large ones are slow. Compare with `is` or `id()`.
- **Unwrapping BeautifulSoup tags:** `unwrap()` leaves the text in several pieces, and `markdownify` then misses what it has to escape, such as `1` and `. a`. Call `smooth()` afterwards.
- **Angle brackets in ordinary text:** by default `markdownify` turns `&lt;T&gt;` into `<T>`, which Markdown reads as a tag. Pass `escape_misc=True`.
- **Defaults of `markdownify`:** each of these needs an override.

  | Input | Default result |
  |---|---|
  | `<q>` | Adds `"` around the text, which the book does not contain |
  | `<sup>`, `<ruby>`, `<strike>` | Drops the tag and keeps the text |
  | `<dl>` | Writes `: `, which GitHub shows as text |
  | `<pre>` that contains a line of three backticks | Writes a fence of three backticks, which that line closes |
  | A pipe character in code inside a table | Leaves it unescaped, which splits the cell |
  | Image in a heading or table cell | Keeps only the alternative text |

  Make the fence longer than any run of backticks in the code, and put a backslash before the pipe.

## Comparing the Markdown with the EPUB

- **Markdown to plain text:** `markdown-it-py` percent-decodes the visible text of a link such as `<https://example.com/a%20b>`, which looks like a difference from the EPUB. Replace its `normalizeLinkText` with a function that returns the URL unchanged.
- **Lost spaces:** a comparison that ignores whitespace outside code does not notice a lost space between two words. Check spaces between inline elements in the conversion tests.
