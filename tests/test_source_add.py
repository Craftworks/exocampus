"""Tests of `exocampus source add`."""

import pytest
from conftest import Host
from epub_builder import build_epub, nav_entry


def test_missing_config_file_shows_what_to_write_and_where(host: Host) -> None:
    result = host.run("source", "add", "book.epub")

    assert result.returncode == 1
    assert result.stdout == ""
    assert str(host.config_file) in result.stderr
    assert 'exogram_path = "/path/to/exogram"' in result.stderr
    assert "Traceback" not in result.stderr


def test_config_file_without_the_key_shows_what_to_write(host: Host) -> None:
    host.write_config("")

    result = host.run("source", "add", "book.epub")

    assert result.returncode == 1
    assert str(host.config_file) in result.stderr
    assert 'exogram_path = "/path/to/exogram"' in result.stderr
    assert "Traceback" not in result.stderr


def test_broken_config_file_is_named_with_the_position(host: Host) -> None:
    host.write_config("exogram_path = /no/quotes\n")

    result = host.run("source", "add", "book.epub")

    assert result.returncode == 1
    assert str(host.config_file) in result.stderr
    assert "line 1" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("value", ['"relative/exogram"', '""', "1"])
def test_location_that_is_not_an_absolute_path_is_refused(
    host: Host, value: str
) -> None:
    host.write_config(f"exogram_path = {value}\n")

    result = host.run("source", "add", "book.epub")

    assert result.returncode == 1
    assert "absolute path" in result.stderr
    assert str(host.config_file) in result.stderr
    assert "Traceback" not in result.stderr


def test_configured_exogram_that_does_not_exist_is_named(host: Host) -> None:
    exogram = host.home / "exogram"
    host.write_config(f'exogram_path = "{exogram}"\n')

    result = host.run("source", "add", "book.epub")

    assert result.returncode == 1
    assert f"no directory at {exogram}\n" in result.stderr
    assert str(host.config_file) in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("location", ["{home}/exogram", "~/exogram"])
def test_configured_exogram_is_accepted(
    host: Host, location: str
) -> None:
    exogram = host.home / "exogram"
    exogram.mkdir()
    host.write_config(f'exogram_path = "{location.format(home=host.home)}"\n')

    epub = build_epub(
        host.home / "book.epub",
        {"a.xhtml": "<p>A.</p>"},
        nav=nav_entry("A", "../text/a.xhtml"),
    )

    result = host.run("source", "add", str(epub), "--id", "book")

    assert result.stderr == ""
    assert result.returncode == 0
    assert (exogram / "texts" / "book" / "001.md").exists()


@pytest.mark.parametrize(
    "env",
    [{}, {"XDG_CONFIG_HOME": ""}, {"XDG_CONFIG_HOME": "relative"}],
    ids=["unset", "empty", "relative"],
)
def test_config_file_is_in_dot_config_by_default(
    host: Host, env: dict[str, str]
) -> None:
    result = host.run("source", "add", "book.epub", env=env)

    assert result.returncode == 1
    assert str(host.home / ".config" / "exocampus" / "config.toml") in result.stderr
    assert "Traceback" not in result.stderr
