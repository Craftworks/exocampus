"""Tests of the screen on which the curator approves what `source add` writes."""

import re
from pathlib import Path

import pytest
import yaml
from conftest import Host
from epub_builder import build_epub, nav_entry


def build_book(path: Path, title: str = "The Paper Garden") -> Path:
    """Write an EPUB with two chapters on a single level, and return its path."""
    return build_epub(
        path,
        {
            "front.xhtml": "<p>For the moths.</p>",
            "a.xhtml": "<h1>Seeds</h1>\n<p>Fold the <b>paper</b>.</p>",
            "b.xhtml": "<h1>Water</h1><p>Pour.</p>",
        },
        nav=nav_entry("On Seeds", "../text/a.xhtml")
        + nav_entry("On Water", "../text/b.xhtml"),
        title=f"<dc:title>{title}</dc:title>",
    )


def split_lines(screen: str) -> list[list[str]]:
    """Return the words of each line."""
    return [line.split() for line in screen.splitlines()]


def read_box(screen: str) -> list[list[str]]:
    """Return the words of each line in the box about the book."""
    return [line.strip("│ ").split() for line in screen.splitlines() if "│" in line]


def test_enter_accepts_the_proposed_id(host: Host, exogram: Path) -> None:
    epub = build_book(host.home / "given.epub")

    result = host.run_in_terminal("source", "add", str(epub), typed="\n\n")

    assert result.returncode == 0
    assert ["Main", "title", "?", "The", "Paper", "Garden"] in read_box(result.stderr)
    assert "the-paper-garden" in result.stderr
    lines = split_lines(result.stderr)
    assert ["001.md", "18", "On", "Seeds"] in lines
    assert ["002.md", "10", "On", "Water"] in lines
    [front] = [line for line in lines if line[:1] == ["000.md"]]
    assert front[1] == "12"
    assert "before the first entry" in " ".join(front)
    directory = exogram / "texts" / "the-paper-garden"
    assert result.stdout == f"Wrote 3 chapter files to {directory}\n"
    assert {file.name for file in directory.iterdir()} == {
        "000.md",
        "001.md",
        "002.md",
        "source.yaml",
    }
    copies = host.home / "xdg-data" / "exocampus" / "sources"
    assert [file.name for file in copies.iterdir()] == ["the-paper-garden.epub"]


@pytest.mark.parametrize(
    ("file_name", "matches"),
    [("the-paper-garden.epub", True), ("the-paper-garden-2e.epub", False)],
)
def test_proposed_id_that_matches_the_file_name_is_confirmed(
    host: Host, exogram: Path, file_name: str, matches: bool
) -> None:
    epub = build_book(host.home / file_name)

    result = host.run_in_terminal("source", "add", str(epub), typed="\n\n")

    assert result.returncode == 0
    assert "Source ID:      the-paper-garden" in result.stderr
    assert ("(matches the file name)" in result.stderr) == matches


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


def read_record(exogram: Path, source_id: str) -> dict[str, object]:
    record = yaml.safe_load(
        (exogram / "texts" / source_id / "source.yaml").read_bytes()
    )
    assert isinstance(record, dict)
    return record


def assert_nothing_written(host: Host, exogram: Path) -> None:
    assert list(exogram.iterdir()) == []
    assert not (host.home / "xdg-data").exists()


def test_id_is_settled_before_the_files_and_they_follow_the_level(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), typed="paper\n1\n2\n\n"
    )

    assert result.returncode == 0
    before, first, second = re.split(r"\n *File ", result.stderr)
    proposal = before.index("Source ID:      the-paper-garden")
    assert proposal < before.index("At which level")
    assert "Level 1: 1 entry  (chapters)" in first
    assert "Level 2: 2 entries\n" in first
    assert "Level 3: 1 entry\n" in first
    assert ["001.md", "19", "Part", "One"] in split_lines(first)
    assert "002.md" not in first
    assert "Level 1: 1 entry\n" in second
    assert "Level 2: 2 entries  (chapters)" in second
    assert ["001.md", "5", "Part", "One"] in split_lines(second)
    assert ["002.md", "9", "On", "Seeds"] in split_lines(second)
    assert ["003.md", "5", "On", "Water"] in split_lines(second)
    for plan in (first, second):
        assert "Source ID:      paper\n" in plan
        assert "Use it as the source ID" not in plan
    assert read_record(exogram, "paper")["chapter_level"] == 2
    assert (exogram / "texts" / "paper" / "003.md").exists()
    assert [file.name for file in (exogram / "texts").iterdir()] == ["paper"]


def test_level_that_does_not_exist_is_asked_for_again(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="\n0\n4\nx\n3\n\n"
    )

    assert result.returncode == 0
    assert result.stderr.count("Type a number from 1 to 3.") == 4
    assert read_record(exogram, "book")["chapter_level"] == 3


def test_only_another_level_can_be_chosen_with_the_files(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="2\n2\n4\n0\n3\n\n"
    )

    assert result.returncode == 0
    lines = split_lines(result.stderr)
    assert ["1,", "3", "Change", "the", "chapter", "level"] in lines
    assert ["1,", "2", "Change", "the", "chapter", "level"] in lines
    assert result.stderr.count("is not one of the choices") == 3
    assert read_record(exogram, "book")["chapter_level"] == 3


def test_given_level_is_shown_for_approval(host: Host, exogram: Path) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--toc-depth", "2", typed="\n\n"
    )

    assert result.returncode == 0
    assert read_record(exogram, "the-paper-garden")["chapter_level"] == 2


def test_answer_that_is_no_choice_does_not_accept(host: Host, exogram: Path) -> None:
    epub = build_book(host.home / "given.epub")

    result = host.run_in_terminal("source", "add", str(epub), typed="\nother\n1\n\x04")

    assert result.returncode == 1
    assert result.stderr.count("is not one of the choices") == 2
    assert_nothing_written(host, exogram)


def test_id_is_asked_for_when_the_title_gives_none(host: Host, exogram: Path) -> None:
    epub = build_book(host.home / "given.epub", "紙の庭")

    result = host.run_in_terminal(
        "source", "add", str(epub), typed="紙\nPaper Garden\n\nkami\n\n"
    )

    assert result.returncode == 0
    assert "紙の庭" in result.stderr
    assert "No source ID can be made from the title" in result.stderr
    assert result.stderr.count("Use only lowercase ASCII letters") == 3
    assert (exogram / "texts" / "kami" / "001.md").exists()


def test_id_in_use_is_shown_and_another_is_asked_for(
    host: Host, exogram: Path
) -> None:
    first = build_book(host.home / "first.epub")
    assert host.run("source", "add", str(first), "--id", "other").returncode == 0
    second = build_book(host.home / "second.epub", "Another Garden")
    used = exogram / "texts" / "the-paper-garden"
    assert host.run("source", "add", str(second), "--id", used.name).returncode == 0
    before = (used / "source.yaml").read_bytes()
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--toc-depth", "1", typed="other\npaper\n\n"
    )

    assert result.returncode == 0
    assert f"already in use by {used}\n" in result.stderr
    assert f"already in use by {exogram / 'texts' / 'other'}\n" in result.stderr
    assert result.stderr.count("If that is the same book, cancel") == 2
    assert (exogram / "texts" / "paper" / "001.md").exists()
    assert (used / "source.yaml").read_bytes() == before


def keep_epub(host: Host, source_id: str, content: bytes) -> Path:
    """Put a file where the tool keeps the EPUB of `source_id`; return its path."""
    kept = host.home / "xdg-data" / "exocampus" / "sources" / f"{source_id}.epub"
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(content)
    return kept


def test_id_of_another_kept_epub_is_not_offered_for_approval(
    host: Host, exogram: Path
) -> None:
    epub = build_book(host.home / "given.epub")
    proposed = keep_epub(host, "the-paper-garden", b"another book")
    typed = keep_epub(host, "other", b"a third book")

    result = host.run_in_terminal(
        "source", "add", str(epub), typed="other\npaper\n\n"
    )

    assert result.returncode == 0
    assert f"already in use by {proposed}\n" in result.stderr
    assert f"already in use by {typed}\n" in result.stderr
    assert result.stderr.count("Accept and write") == 1
    assert (exogram / "texts" / "paper" / "001.md").exists()
    assert proposed.read_bytes() == b"another book"


def test_id_under_which_the_same_epub_is_kept_is_proposed(
    host: Host, exogram: Path
) -> None:
    epub = build_book(host.home / "given.epub")
    keep_epub(host, "the-paper-garden", epub.read_bytes())

    result = host.run_in_terminal("source", "add", str(epub), typed="\n\n")

    assert result.returncode == 0
    assert (exogram / "texts" / "the-paper-garden" / "001.md").exists()


def test_given_id_of_another_kept_epub_is_refused_before_the_screen(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    kept = keep_epub(host, "book", b"another book")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="1\n\n"
    )

    assert result.returncode == 1
    assert str(kept) in result.stderr
    assert "Chapter level" not in result.stderr
    assert list(exogram.iterdir()) == []


@pytest.mark.parametrize(
    "typed", ["\x04", "q\n", "\n\x04", "\n2\n\x04", "paper\n2\n1\nexit\n"]
)
def test_cancelling_writes_nothing(host: Host, exogram: Path, typed: str) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal("source", "add", str(epub), typed=typed)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    assert_nothing_written(host, exogram)


def test_id_given_as_an_option_is_refused_before_the_screen(
    host: Host, exogram: Path
) -> None:
    used = exogram / "texts" / "book"
    used.mkdir(parents=True)
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal("source", "add", str(epub), "--id", "book", typed="")

    assert result.returncode == 1
    assert str(used) in result.stderr
    assert "Chapter level" not in result.stderr


@pytest.mark.parametrize("options", [[], ["--toc-depth", "1"]])
def test_no_approval_is_asked_when_the_options_settle_everything(
    host: Host, exogram: Path, options: list[str]
) -> None:
    build = build_book_in_parts if options else build_book
    epub = build(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", *options, typed=""
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert (exogram / "texts" / "book" / "001.md").exists()


def test_no_approval_is_asked_for_an_epub_that_is_already_added(
    host: Host, exogram: Path
) -> None:
    epub = build_book(host.home / "given.epub")
    assert host.run("source", "add", str(epub), "--id", "book").returncode == 0
    renamed = epub.rename(host.home / "renamed.epub")

    result = host.run_in_terminal("source", "add", str(renamed), typed="")

    assert result.returncode == 0
    assert result.stderr == ""
    assert [file.name for file in (exogram / "texts").iterdir()] == ["book"]


@pytest.mark.parametrize("record", ["{", ""])
def test_unreadable_record_stops_the_run_before_the_screen(
    host: Host, exogram: Path, record: str
) -> None:
    """It may belong to the same EPUB, which must not get a second ID."""
    broken = exogram / "texts" / "broken" / "source.yaml"
    broken.parent.mkdir(parents=True)
    broken.write_text(record, encoding="utf-8")
    epub = build_book(host.home / "given.epub")

    result = host.run_in_terminal("source", "add", str(epub), typed="")

    assert result.returncode == 1
    assert str(broken) in result.stderr
    assert "Traceback" not in result.stderr
    assert "Accept and write" not in result.stderr


@pytest.mark.parametrize(
    ("options", "missing"),
    [
        ([], ["--id", "--toc-depth"]),
        (["--id", "book"], ["--toc-depth"]),
        (["--toc-depth", "1"], ["--id"]),
    ],
)
def test_missing_options_are_named_without_a_terminal(
    host: Host, exogram: Path, options: list[str], missing: list[str]
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run("source", "add", str(epub), *options)

    assert result.returncode == 1
    assert result.stdout == ""
    named = [name for name in ["--id", "--toc-depth"] if name in result.stderr]
    assert named == missing
    assert_nothing_written(host, exogram)


@pytest.mark.parametrize(
    ("title_page", "expected"),
    [
        # The title page shows the subtitle as a text of its own.
        (
            "<p>THE PAPER GARDEN</p><p>All About <i>Folded</i> Moths</p>",
            "the-paper-garden",
        ),
        # It shows the whole title in one piece, so "Folded Moths" is no subtitle.
        (
            "<h1>The Paper Garden All About Folded Moths</h1>"
            "<p>All about folded moths</p>",
            "the-paper-garden-all-about-folded-moths",
        ),
        # A short phrase from the title can stand anywhere.
        ("<p>Folded moths</p>", "the-paper-garden-all-about-folded-moths"),
    ],
)
def test_subtitle_on_the_title_page_is_left_out_of_the_proposed_id(
    host: Host, exogram: Path, title_page: str, expected: str
) -> None:
    epub = build_epub(
        host.home / "given.epub",
        {"title.xhtml": title_page, "a.xhtml": "<h1>Seeds</h1>"},
        nav=nav_entry("Seeds", "../text/a.xhtml"),
        title="<dc:title>The Paper Garden All About Folded Moths</dc:title>",
    )

    result = host.run_in_terminal("source", "add", str(epub), typed="\n\n")

    assert result.returncode == 0
    assert (exogram / "texts" / expected / "001.md").exists()


def test_title_is_shown_as_it_is_written(host: Host, exogram: Path) -> None:
    epub = build_book(host.home / "given.epub", "Paper [bold]:key:Garden")

    result = host.run_in_terminal("source", "add", str(epub), typed="paper\n\n")

    assert result.returncode == 0
    assert "Paper [bold]:key:Garden" in result.stderr


@pytest.mark.parametrize(
    ("title", "title_page", "main", "subtitle", "reason"),
    [
        (
            "Paper Garden All About Moths",
            "<p>Paper Garden</p><p>All About Moths</p>",
            "✓ Paper Garden",
            "✓ All About Moths",
            "the title page shows the subtitle",
        ),
        (
            "Paper Garden: All About Moths",
            "<p>x</p>",
            "✓ Paper Garden",
            "✓ All About Moths",
            "punctuation in the title",
        ),
        (
            "Paper Garden",
            "<h1>Paper Garden</h1>",
            "✓ Paper Garden",
            "? unknown",
            "in one piece",
        ),
        (
            "Paper Garden",
            "<p>x</p>",
            "? Paper Garden",
            "? unknown",
            "nothing in the EPUB shows",
        ),
        ("", "<p>x</p>", "? unknown", "? unknown", "the EPUB states no title"),
    ],
)
def test_screen_shows_how_the_title_was_divided(
    host: Host,
    exogram: Path,
    title: str,
    title_page: str,
    main: str,
    subtitle: str,
    reason: str,
) -> None:
    epub = build_epub(
        host.home / "given.epub",
        {"title.xhtml": title_page, "a.xhtml": "<h1>Seeds</h1>"},
        nav=nav_entry("Seeds", "../text/a.xhtml"),
        title=f"<dc:title>{title}</dc:title>",
    )

    result = host.run_in_terminal("source", "add", str(epub), typed="q\n")

    rows = read_box(result.stderr)
    assert ["Main", "title", *main.split()] in rows
    assert ["Subtitle", *subtitle.split()] in rows
    assert reason in result.stderr


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("urn:isbn:978-0-00-000000-2", "✓ 9780000000002"),
        ("0-00-000001-9", "✓ 0000000019"),
        ("9780000000003", "? unknown"),
        ("1234567890", "? unknown"),
    ],
)
def test_screen_shows_a_valid_isbn(
    host: Host, exogram: Path, identifier: str, expected: str
) -> None:
    epub = build_epub(
        host.home / "given.epub",
        {"a.xhtml": "<h1>Seeds</h1>"},
        nav=nav_entry("Seeds", "../text/a.xhtml"),
        title="<dc:title>Paper</dc:title>"
        f"<dc:identifier>{identifier}</dc:identifier>",
    )

    result = host.run_in_terminal("source", "add", str(epub), typed="q\n")

    assert ["ISBN", *expected.split()] in read_box(result.stderr)
