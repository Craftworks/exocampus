"""Tests of the `exocampus` command as a whole, and of its installed executable."""

from pathlib import Path

from conftest import Host
from epub_builder import build_book


def test_help_describes_the_tool(host: Host) -> None:
    result = host.run("--help")

    assert result.returncode == 0
    assert "Extract claims from sources" in result.stdout
    assert result.stderr == ""


def test_installed_command_writes_its_result_to_stdout(
    host: Host, exogram: Path
) -> None:
    epub = build_book(host.home / "given.epub")

    result = host.run_installed("source", "add", str(epub), "--id", "book")

    assert result.returncode == 0
    directory = exogram / "texts" / "book"
    assert result.stdout.endswith(f" to {directory}\n")
    assert result.stderr == ""
    assert (directory / "001.md").exists()


def test_installed_command_shows_an_error_on_stderr_and_exits_with_1(
    host: Host,
) -> None:
    exogram = host.home / "exogram"
    host.write_config(f'exogram_path = "{exogram}"\n')

    result = host.run_installed("source", "add", "book.epub")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == (
        f"Error: There is no directory at {exogram}\n"
        "Create or clone Exogram there, or correct exogram_path in "
        f"{host.config_file}\n"
    )
