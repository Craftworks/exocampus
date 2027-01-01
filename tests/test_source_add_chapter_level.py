"""Tests of how `source add` lets a model infer the chapter level."""

import os
import time
from pathlib import Path

import pytest
from conftest import Host, read_record
from epub_builder import build_book_in_parts, build_epub, nav_entry

from exocampus.source import chapter_level
from exocampus.source.epub import read_epub


def test_model_infers_the_level_from_the_table_of_contents_alone(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2\n")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="\n"
    )

    assert result.returncode == 0
    assert "Chapter level:  2  (inferred by claude-sonnet-5-6)" in result.stderr
    assert read_record(exogram, "book")["chapter_level"] == 2
    [call] = host.read_claude_calls()
    assert call["input"].splitlines() == [
        "Level 1: Part One",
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


def test_curator_can_change_the_inferred_level(host: Host, exogram: Path) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("1")

    result = host.run_in_terminal(
        "source", "add", str(epub), "--id", "book", typed="3\n\n"
    )

    assert result.returncode == 0
    assert "Chapter level:  1  (inferred by claude-sonnet-5-6)\n" in result.stderr
    assert "Chapter level:  3\n" in result.stderr
    assert read_record(exogram, "book")["chapter_level"] == 3
    assert len(host.read_claude_calls()) == 1


def test_model_works_while_the_curator_settles_the_id(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2")

    result = host.run_in_terminal(
        "source",
        "add",
        str(epub),
        typed="book\n\n",
        before_typing=host.wait_for_claude_call,
    )

    assert result.returncode == 0
    assert read_record(exogram, "book")["chapter_level"] == 2
    assert len(host.read_claude_calls()) == 1


def test_failure_of_the_model_is_shown_after_the_id_is_settled(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("Not logged in", status=1)

    result = host.run_in_terminal(
        "source",
        "add",
        str(epub),
        typed="book\n2\n\n",
        before_typing=host.wait_for_claude_call,
    )

    assert result.returncode == 0
    before, _ = result.stderr.split("claude failed: Not logged in")
    assert "> book\n" in before
    assert read_record(exogram, "book")["chapter_level"] == 2


def test_cancelling_at_the_id_does_not_wait_for_the_model(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2", seconds=20)
    calls = []

    result = host.run_in_terminal(
        "source",
        "add",
        str(epub),
        typed="q\n",
        before_typing=lambda: calls.append(host.wait_for_claude_call()),
    )

    assert result.returncode == 1
    assert list(exogram.iterdir()) == []
    with pytest.raises(ProcessLookupError):
        os.kill(calls[0]["process_id"], 0)


def test_enter_typed_while_waiting_does_not_accept_the_files(
    host: Host, exogram: Path
) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2", seconds=1)

    result = host.run_in_terminal(
        "source",
        "add",
        str(epub),
        "--id",
        "book",
        typed_while_waiting="\n",
        typed="\x04",
    )

    assert "inferred by" in result.stderr
    assert result.returncode == 1
    assert list(exogram.iterdir()) == []


@pytest.mark.parametrize(
    ("answer", "status", "reason"),
    [
        ("Not logged in", 1, "claude failed: Not logged in"),
        ("2", 1, "claude failed: 2"),
        ("x" * 300, 1, "claude failed: " + "x" * 200),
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
    assert read_record(exogram, "book")["chapter_level"] == 2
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
    assert read_record(exogram, "book")["chapter_level"] == 2


def test_model_that_does_not_respond_is_given_up(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tested directly, because the command would wait for the real time limit."""
    book = read_epub(build_book_in_parts(host.home / "given.epub"))
    host.install_claude("2", seconds=20)
    monkeypatch.setenv("PATH", str(host.programs))
    monkeypatch.setattr(chapter_level, "TIME_LIMIT", 1)
    start = time.monotonic()

    with (
        chapter_level.ChapterLevelInference(book.toc) as inference,
        pytest.raises(chapter_level.InferenceError, match="no answer within 1 s"),
    ):
        inference.wait()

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
    assert read_record(exogram, "book")["chapter_level"] == 2
    assert host.read_claude_calls() == []


def test_model_is_not_called_without_a_terminal(host: Host, exogram: Path) -> None:
    epub = build_book_in_parts(host.home / "given.epub")
    host.install_claude("2")

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.returncode == 1
    assert "--toc-depth" in result.stderr
    assert host.read_claude_calls() == []
