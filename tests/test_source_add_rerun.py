"""Tests of `exocampus source add` on a book or an ID that Exogram already has."""

from pathlib import Path

import pytest
import yaml
from conftest import Host, list_files
from epub_builder import build_epub, nav_entry

from exocampus.errors import CuratorError
from exocampus.source.store import SourceStore


def build_book(path: Path, text: str = "Fold.") -> Path:
    """Write an EPUB with a part of two chapters, and return its path."""
    return build_epub(
        path,
        {
            "part.xhtml": f"<h1>Paper</h1><p>{text}</p>",
            "a.xhtml": "<h2>Seeds</h2>",
            "b.xhtml": "<h2>Water</h2>",
        },
        nav=nav_entry(
            "Paper",
            "../text/part.xhtml",
            nav_entry("Seeds", "../text/a.xhtml")
            + nav_entry("Water", "../text/b.xhtml"),
        ),
    )


def add_book(host: Host) -> Path:
    """Add a book as `book` at level 2, and return the path of its EPUB."""
    epub = build_book(host.home / "given.epub")
    result = host.run("source", "add", str(epub), "--id", "book", "--toc-depth", "2")
    assert result.returncode == 0, result.stderr
    return epub


@pytest.mark.parametrize("options", [[], ["--id", "book"]])
def test_rerun_under_another_file_name_gives_identical_output(
    host: Host, exogram: Path, options: list[str]
) -> None:
    epub = add_book(host)
    before = list_files(exogram)
    chapter = exogram / "texts" / "book" / "001.md"
    chapter.write_text("Changed by hand.", encoding="utf-8")
    renamed = epub.rename(host.home / "renamed.epub")

    # Without a terminal, so the run fails if it needs an answer.
    result = host.run("source", "add", str(renamed), *options)

    assert result.stderr == ""
    assert result.returncode == 0
    assert list_files(exogram) == before
    assert [entry.name for entry in exogram.iterdir()] == ["texts"]


def test_another_level_replaces_the_text_and_the_recorded_level(
    host: Host, exogram: Path
) -> None:
    epub = add_book(host)
    directory = exogram / "texts" / "book"
    assert (directory / "003.md").exists()

    result = host.run("source", "add", str(epub), "--toc-depth", "1")

    assert result.returncode == 0
    files = list_files(directory)
    assert yaml.safe_load(files.pop("source.yaml"))["chapter_level"] == 1
    assert files == {"001.md": b"# Paper\n\nFold.\n\n## Seeds\n\n## Water\n"}

    # The new level is the recorded one from now on.
    assert host.run("source", "add", str(epub)).returncode == 0
    assert list_files(directory).keys() == {"001.md", "source.yaml"}


def test_second_id_for_the_same_epub_is_refused(host: Host, exogram: Path) -> None:
    epub = add_book(host)
    before = list_files(host.home)

    result = host.run("source", "add", str(epub), "--id", "other")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "already added as book" in result.stderr
    assert list_files(host.home) == before


def test_id_of_another_epub_is_refused(host: Host, exogram: Path) -> None:
    add_book(host)
    other = build_book(host.home / "other.epub", "Another text.")
    before = list_files(host.home)

    result = host.run("source", "add", str(other), "--id", "book", "--toc-depth", "1")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "The source ID book is already in use" in result.stderr
    assert list_files(host.home) == before


@pytest.mark.parametrize("options", [[], ["--id", "book"], ["--id", "other"]])
@pytest.mark.parametrize(
    "record",
    [
        None,
        "",
        "{",
        "format_version: 1\nchapter_level: 1\n",
        f"format_version: 2\nepub_sha256: {'0' * 63}a\nchapter_level: 1\n",
    ],
    ids=["missing", "empty", "not YAML", "without a hash", "of a later version"],
)
def test_directory_without_a_readable_record_stops_every_run(
    host: Host, exogram: Path, record: str | None, options: list[str]
) -> None:
    """It may hold the same book, which must not get a second ID."""
    epub = add_book(host)
    record_file = exogram / "texts" / "book" / "source.yaml"
    record_file.unlink()
    if record is not None:
        record_file.write_text(record, encoding="utf-8")
    before = list_files(host.home)

    result = host.run("source", "add", str(epub), "--toc-depth", "1", *options)

    assert result.returncode == 1
    assert result.stdout == ""
    assert str(record_file) in result.stderr
    assert "Traceback" not in result.stderr
    assert list_files(host.home) == before


def test_failed_rebuild_leaves_the_existing_text(host: Host, exogram: Path) -> None:
    epub = add_book(host)
    before = list_files(exogram)
    # A file in place of the directory stops the writing for every user, root too.
    sources = host.home / "xdg-data" / "exocampus" / "sources"
    (sources / "book.epub").unlink()
    sources.rmdir()
    sources.write_text("", encoding="utf-8")

    result = host.run("source", "add", str(epub), "--toc-depth", "1")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert list_files(exogram) == before
    assert [entry.name for entry in exogram.iterdir()] == ["texts"]


def test_rebuild_killed_during_the_replacement_is_repaired(
    host: Host, exogram: Path
) -> None:
    """The old text was moved away, and the new one was not yet in its place."""
    epub = add_book(host)
    before = list_files(exogram)
    temporary = exogram / ".exocampus-tmp"
    (temporary / "new").mkdir(parents=True)
    (temporary / "new" / "001.md").write_text("New.", encoding="utf-8")
    (temporary / "old").mkdir()
    (exogram / "texts" / "book").rename(temporary / "old" / "book")

    result = host.run("source", "add", str(epub))

    assert result.stderr == ""
    assert result.returncode == 0
    assert list_files(exogram) == before
    assert [entry.name for entry in exogram.iterdir()] == ["texts"]


def test_directory_that_cannot_be_a_source_is_ignored(
    host: Host, exogram: Path
) -> None:
    (exogram / "texts" / ".notes").mkdir(parents=True)

    add_book(host)

    assert (exogram / "texts" / "book" / "001.md").exists()


# These use the store directly: a test cannot make a single file operation fail
# through the command.


def save_text(home: Path, text: str) -> None:
    """Save `text` as the only chapter file of `book` in the Exogram at `home`."""
    SourceStore(home, home / "data").save(
        "book",
        epub=b"EPUB",
        language="en",
        chapter_level=1,
        markdown_files={"001.md": text},
    )


def test_remains_of_a_replaced_text_never_come_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_text(tmp_path, "Old.")
    with monkeypatch.context() as patch:
        patch.setattr("shutil.rmtree", lambda *arguments, **options: None)
        save_text(tmp_path, "New.")
    directory = tmp_path / "texts" / "book"
    assert (directory / "001.md").read_text(encoding="utf-8") == "New."
    directory.rename(tmp_path / "removed")

    assert SourceStore(tmp_path, tmp_path / "data").find_by_epub(b"EPUB") is None


@pytest.mark.parametrize("old_text_comes_back", [True, False])
def test_failed_replacement_keeps_the_old_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old_text_comes_back: bool
) -> None:
    save_text(tmp_path, "Old.")
    directory = tmp_path / "texts" / "book"
    rename = Path.rename
    failures = 1 if old_text_comes_back else 2

    def fail_to_fill(self: Path, target: Path) -> Path:
        nonlocal failures
        if target == directory and failures:
            failures -= 1
            raise OSError("the disk is gone")
        return rename(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", fail_to_fill)
        with pytest.raises(CuratorError) as raised:
            save_text(tmp_path, "New.")

    if old_text_comes_back:
        assert (directory / "001.md").read_text(encoding="utf-8") == "Old."
    else:
        kept = tmp_path / ".exocampus-tmp" / "old" / "book"
        assert str(kept) in str(raised.value)
        assert (kept / "001.md").read_text(encoding="utf-8") == "Old."
        assert SourceStore(tmp_path, tmp_path / "data").find_by_epub(b"EPUB")
        assert (directory / "001.md").read_text(encoding="utf-8") == "Old."
