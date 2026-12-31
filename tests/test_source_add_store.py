"""Tests of what `exocampus source add` leaves behind when it succeeds or fails."""

from pathlib import Path

import pytest
from conftest import Host
from epub_builder import build_epub, nav_entry


def build_book(path: Path, text: str = "Fold the paper.") -> Path:
    """Write an EPUB with one chapter that holds `text`, and return its path."""
    return build_epub(
        path, {"a.xhtml": f"<p>{text}</p>"}, nav=nav_entry("A", "../text/a.xhtml")
    )


@pytest.mark.parametrize(
    ("data_home", "expected"),
    [
        ("{home}/data", "data"),
        (None, ".local/share"),
        ("", ".local/share"),
        ("relative", ".local/share"),
    ],
    ids=["set", "unset", "empty", "relative"],
)
def test_copy_of_the_epub_is_kept_under_the_source_id(
    host: Host, exogram: Path, data_home: str | None, expected: str
) -> None:
    epub = build_book(host.home / "given.epub")
    content = epub.read_bytes()
    env = {"XDG_CONFIG_HOME": str(host.home / "xdg-config")}
    if data_home is not None:
        env["XDG_DATA_HOME"] = data_home.format(home=host.home)

    result = host.run("source", "add", str(epub), "--id", "book", env=env)

    assert result.stderr == ""
    assert result.returncode == 0
    sources = host.home / expected / "exocampus" / "sources"
    assert [file.name for file in sources.iterdir()] == ["book.epub"]
    assert (sources / "book.epub").read_bytes() == content
    assert epub.read_bytes() == content


def test_run_that_cannot_keep_the_epub_leaves_exogram_unchanged(
    host: Host, exogram: Path
) -> None:
    epub = build_book(host.home / "given.epub")
    # A file in place of the directory stops the writing for every user, root too.
    data_home = host.home / "xdg-data"
    data_home.write_text("", encoding="utf-8")

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert result.stdout == ""
    assert str(data_home / "exocampus" / "sources" / "book.epub") in result.stderr
    assert "Traceback" not in result.stderr
    assert list(exogram.iterdir()) == []

    data_home.unlink()
    assert host.run("source", "add", str(epub), "--id", "book").returncode == 0


def test_different_epub_stored_under_the_id_is_left_alone(
    host: Host, exogram: Path
) -> None:
    epub = build_book(host.home / "given.epub")
    stored = host.home / "xdg-data" / "exocampus" / "sources" / "book.epub"
    stored.parent.mkdir(parents=True)
    build_book(stored, "Another book.")
    content = stored.read_bytes()

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert result.stdout == ""
    assert str(stored) in result.stderr
    assert "Traceback" not in result.stderr
    assert stored.read_bytes() == content
    assert list(stored.parent.iterdir()) == [stored]
    assert list(exogram.iterdir()) == []


def test_leftovers_of_an_interrupted_run_are_removed(host: Host, exogram: Path) -> None:
    """The next run cleans up, also when it adds another source."""
    staging = exogram / ".exocampus-tmp"
    staging.mkdir()
    (staging / "009.md").write_text("Cut sh", encoding="utf-8")
    sources = host.home / "xdg-data" / "exocampus" / "sources"
    sources.mkdir(parents=True)
    (sources / ".partial").write_bytes(b"PK")
    epub = build_book(host.home / "given.epub")

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.stderr == ""
    assert result.returncode == 0
    assert {file.name for file in exogram.rglob("*")} == {
        "texts",
        "book",
        "001.md",
        "source.yaml",
    }
    assert [file.name for file in sources.iterdir()] == ["book.epub"]


def test_identical_epub_stored_under_the_id_is_accepted(
    host: Host, exogram: Path
) -> None:
    """The curator can also add a book from the copy that the tool keeps."""
    stored = host.home / "xdg-data" / "exocampus" / "sources" / "book.epub"
    stored.parent.mkdir(parents=True)
    content = build_book(stored).read_bytes()

    result = host.run("source", "add", str(stored), "--id", "book")

    assert result.stderr == ""
    assert result.returncode == 0
    assert (exogram / "texts" / "book" / "001.md").exists()
    assert stored.read_bytes() == content
    assert list(stored.parent.iterdir()) == [stored]
