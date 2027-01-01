"""Tests of how `source add` lets a model infer the chapter level."""

import time
from pathlib import Path

import pytest
import yaml
from conftest import Host
from epub_builder import build_epub, nav_entry

from exocampus.source import chapter_level
from exocampus.source.epub import read_epub


def build_book_in_parts(path: Path) -> Path:
    """Write an EPUB with one part, two chapters and one section."""
    section = nav_entry("On\n  Soil", "../text/a.xhtml#soil")
    return build_epub(
        path,
        {
            "part.xhtml": "<h1>Paper</h1>",
            "a.xhtml": '<h2>Seeds</h2><h3 id="soil">Loam</h3>',
            "b.xhtml": "<h2>Water</h2>",
        },
        nav=nav_entry(
            "第一部",
            "../text/part.xhtml",
            nav_entry("On Seeds", "../text/a.xhtml", section)
            + nav_entry("On Water", "../text/b.xhtml"),
        ),
    )


def read_chapter_level(exogram: Path) -> object:
    """Return the recorded level of the source `book`."""
    return yaml.safe_load((exogram / "texts/book/source.yaml").read_bytes())[
        "chapter_level"
    ]


def test_model_infers_the_level_from_the_table_of_contents_alone(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2\n")

    result = host.run_in_terminal("source", "add", str(epub), "--id", "book", typed="\n")

    assert result.returncode == 0
    assert "Chapter level:  2  (inferred by claude-sonnet-5-6)" in result.stderr
    assert read_chapter_level(exogram) == 2
    [call] = host.read_claude_calls()
    assert call["input"].splitlines() == [
        "Level 1: 第一部",
        "Level 2: On Seeds",
        "Level 3: On Soil",
        "Level 2: On Water",
    ]
    arguments = call["arguments"]
    assert "-p" in arguments
    assert "--no-session-persistence" in arguments
    assert "--strict-mcp-config" in arguments
    for option, value in [
        ("--model", "claude-sonnet-5-6"),
        ("--setting-sources", ""),
        ("--tools", ""),
    ]:
        assert arguments[arguments.index(option) + 1] == value
    assert "Loam" not in " ".join(arguments)


def test_curator_can_change_the_inferred_level(host: Host, exogram: Path) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("1")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="3\n\n"
    )

    assert result.returncode == 0
    assert "Chapter level:  1  (inferred by claude-sonnet-5-6)\n" in result.stderr
    assert "Chapter level:  3\n" in result.stderr
    assert read_chapter_level(exogram) == 3
    assert len(host.read_claude_calls()) == 1


@pytest.mark.parametrize(
    ("answer", "status", "reason"),
    [
        ("Not logged in", 1, "claude failed: Not logged in"),
        ("2", 1, "claude failed: 2"),
        ("", 1, "claude failed: no reason given"),
        ("", 0, "the answer is not a level: ''"),
        ("0", 0, "the answer is not a level: '0'"),
        ("4", 0, "the answer is not a level: '4'"),
        ("Level 2", 0, "the answer is not a level: 'Level 2'"),
        ("9" * 5000, 0, "the answer is not a level"),
        (b"\xff", 0, "the answer is not a level"),
    ],
)
def test_curator_chooses_the_level_when_the_model_fails(
    host: Host, exogram: Path, answer: str | bytes, status: int, reason: str
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude(answer, status=status)

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="2\n\n"
    )

    assert result.returncode == 0
    assert f"could not infer the chapter level: {reason}" in result.stderr
    assert "At which level" in result.stderr
    assert "inferred by" not in result.stderr
    assert read_chapter_level(exogram) == 2
    assert len(host.read_claude_calls()) == 1


def test_curator_chooses_the_level_when_claude_is_not_installed(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="2\n\n"
    )

    assert result.returncode == 0
    assert "the command claude is not installed" in result.stderr
    assert read_chapter_level(exogram) == 2


def test_model_that_does_not_respond_is_given_up(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tested directly, because the command would wait for the real time limit."""
    book = read_epub(build_book_in_parts(host.home / "given.epub"))
    host.install_claude("2", seconds=20)
    monkeypatch.setenv("PATH", str(host.programs))
    monkeypatch.setattr(chapter_level, "TIME_LIMIT", 1)
    start = time.monotonic()

    with pytest.raises(chapter_level.InferenceError, match="no answer within 1 s"):
        chapter_level.infer_chapter_level(book.toc)

    assert time.monotonic() - start < 10


@pytest.mark.parametrize("options", [[], ["--id", "book"]])
def test_model_is_not_called_for_a_single_level(
    host: Host, exogram: Path, options: list[str]
) -> None:
    epub = build_epub(
        host.home / "given.epub",
        {"a.xhtml": "<h1>Seeds</h1>"},
        nav=nav_entry("On Seeds", "../text/a.xhtml"),
    )
    host.install_claude("1")

    result = host.run_in_terminal("source", "add", str(epub), *options, typed="\n\n")

    assert result.returncode == 0
    assert host.read_claude_calls() == []


def test_model_is_not_called_with_a_given_or_recorded_level(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("1")

    first = host.run_in_terminal(
        "source", "add", str(epub), "--toc-depth", "2", typed="book\n\n"
    )
    rerun = host.run_in_terminal("source", "add", str(epub), typed="")

    assert (first.returncode, rerun.returncode) == (0, 0)
    assert read_chapter_level(exogram) == 2
    assert host.read_claude_calls() == []


def test_model_is_not_called_without_a_terminal(host: Host, exogram: Path) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2")

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert "--toc-depth" in result.stderr
    assert host.read_claude_calls() == []
