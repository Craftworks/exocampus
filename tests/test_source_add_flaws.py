"""Tests of how `exocampus source add` treats an EPUB that has a flaw."""

from pathlib import Path

import pytest
from conftest import Host
from epub_builder import build_epub, nav_entry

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
