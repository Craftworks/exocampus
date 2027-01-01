"""Builds the EPUBs that the tests add."""

import zipfile
from pathlib import Path

PACKAGE = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="id">urn:invented</dc:identifier>
    {title}
    {language}
  </metadata>
  <manifest>
    {toc_item}
    {items}
  </manifest>
  <spine{spine_toc}>
    {itemrefs}
  </spine>
</package>
"""

CONTAINER = """<?xml version="1.0"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
  <rootfiles>
    <rootfile full-path="OEBPS/package.opf"
              media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""

DOCUMENT = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml">
<head><title>File title outside the text</title></head>
<body>{body}</body>
</html>
"""

NAV = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>Contents</title></head>
<body><nav epub:type="landmarks"><ol><li><a href="nowhere.xhtml">Start</a></li></ol></nav>
<nav epub:type="toc"><h1>Contents</h1><ol>{entries}</ol></nav></body>
</html>
"""

NCX = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN"
  "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
<head/><docTitle><text>The Paper Garden</text></docTitle>
<navMap>{entries}</navMap>
</ncx>
"""


ENCRYPTION = """<?xml version="1.0" encoding="UTF-8"?>
<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container"
            xmlns:enc="http://www.w3.org/2001/04/xmlenc#">{files}</encryption>
"""

ENCRYPTED_FILE = """<enc:EncryptedData>
  <enc:EncryptionMethod Algorithm="{algorithm}"/>
  <enc:CipherData><enc:CipherReference URI="{uri}"/></enc:CipherData>
</enc:EncryptedData>
"""


def nav_entry(title: str, target: str, children: str = "") -> str:
    """Return one entry of an EPUB 3 table of contents, with nested entries."""
    nested = f"<ol>{children}</ol>" if children else ""
    return f'<li><a href="{target}">{title}</a>{nested}</li>'


def ncx_entry(title: str, target: str, children: str = "") -> str:
    """Return one entry of an NCX, with nested entries."""
    return (
        f"<navPoint><navLabel><text>{title}</text></navLabel>"
        f'<content src="{target}"/>{children}</navPoint>'
    )


def build_epub(
    path: Path,
    bodies: dict[str, str | bytes],
    *,
    nav: str = "",
    ncx: str = "",
    title: str = "<dc:title>The Paper Garden</dc:title>",
    language: str = "<dc:language>en</dc:language>",
    stylesheets: dict[str, str] | None = None,
    encrypted: dict[str, str] | None = None,
) -> Path:
    """Write an EPUB to `path` and return the path.

    `bodies` maps each file name to the content of its `<body>`, in reading
    order. Content given as bytes becomes the whole file. `nav` and `ncx` hold
    the entries of the table of contents of that kind, which is left out when
    empty. The table of contents lies in its own folder, `OEBPS/toc/`, the text in
    `OEBPS/text/` and the `stylesheets`, by file name, in `OEBPS/css/`. `encrypted`
    maps the path of each file that the EPUB declares as encrypted, as it is written
    there, to the algorithm. The content of these files stays as it is.
    """
    toc_item = ""
    if ncx:
        toc_item += (
            '<item id="ncx" href="toc/toc.ncx" '
            'media-type="application/x-dtbncx+xml"/>'
        )
    if nav:
        toc_item += (
            '<item id="nav" href="toc/nav.xhtml" properties="nav" '
            'media-type="application/xhtml+xml"/>'
        )
    package = PACKAGE.format(
        title=title,
        language=language,
        toc_item=toc_item,
        spine_toc=' toc="ncx"' if ncx else "",
        items="".join(
            f'<item id="text{number}" href="text/{name.replace("#", "%23")}" '
            'media-type="application/xhtml+xml"/>'
            for number, name in enumerate(bodies)
        ),
        itemrefs="".join(
            f'<itemref idref="text{number}"/>' for number in range(len(bodies))
        ),
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", CONTAINER)
        archive.writestr("OEBPS/package.opf", package)
        if nav:
            archive.writestr("OEBPS/toc/nav.xhtml", NAV.format(entries=nav))
        if ncx:
            archive.writestr("OEBPS/toc/toc.ncx", NCX.format(entries=ncx))
        for name, body in bodies.items():
            archive.writestr(
                f"OEBPS/text/{name}",
                body if isinstance(body, bytes) else DOCUMENT.format(body=body),
            )
        for name, css in (stylesheets or {}).items():
            archive.writestr(f"OEBPS/css/{name}", css)
        if encrypted:
            files = "".join(
                ENCRYPTED_FILE.format(uri=uri, algorithm=algorithm)
                for uri, algorithm in encrypted.items()
            )
            archive.writestr(
                "META-INF/encryption.xml", ENCRYPTION.format(files=files)
            )
    return path


def build_book(path: Path, text: str = "Fold the paper.") -> Path:
    """Write an EPUB with one chapter that holds `text`, and return its path."""
    return build_epub(
        path, {"a.xhtml": f"<p>{text}</p>"}, nav=nav_entry("A", "../text/a.xhtml")
    )


def build_book_in_parts(path: Path) -> Path:
    """Write an EPUB with one part, two chapters and one section."""
    section = nav_entry("On Soil", "../text/a.xhtml#soil")
    return build_epub(
        path,
        {
            "part.xhtml": "<h1>Paper</h1>",
            "a.xhtml": '<h2>Seeds</h2><h3 id="soil">Soil</h3>',
            "b.xhtml": "<h2>Water</h2>",
        },
        nav=nav_entry(
            "Part One",
            "../text/part.xhtml",
            nav_entry("On Seeds", "../text/a.xhtml", section)
            + nav_entry("On Water", "../text/b.xhtml"),
        ),
    )
