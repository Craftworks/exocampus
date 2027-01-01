"""Tests of `scripts/sandbox`, which runs `exocampus` apart from the real Exogram."""

import os
import pty
import shutil
import subprocess
from pathlib import Path

from conftest import Host
from epub_builder import build_book

SANDBOX = Path(__file__).parents[1] / "scripts" / "sandbox"


def sandbox_environment(host: Host) -> dict[str, str]:
    """The environment of a developer whose real Exogram is configured."""
    temporary = host.home / "tmp"
    temporary.mkdir(exist_ok=True)
    return {
        "HOME": str(host.home),
        "PATH": os.environ["PATH"],
        "TMPDIR": str(temporary),
        "XDG_CONFIG_HOME": str(host.config_file.parents[1]),
        "XDG_DATA_HOME": str(host.home / "xdg-data"),
    }


def run_sandbox(
    host: Host,
    *arguments: str,
    script: Path = SANDBOX,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the script in the home directory. `env` adds to the environment."""
    return subprocess.run(
        [script, *arguments],
        cwd=host.home,
        env=sandbox_environment(host) | (env or {}),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )


def list_files(directory: Path) -> dict[str, bytes]:
    """Map the path of every file below `directory` to its content."""
    return {
        str(file.relative_to(directory)): file.read_bytes()
        for file in directory.rglob("*")
        if file.is_file()
    }


def test_source_is_written_only_inside_the_sandbox(host: Host, exogram: Path) -> None:
    build_book(host.home / "my book.epub")
    before = list_files(host.home)

    result = run_sandbox(host, "source", "add", "my book.epub", "--id", "book")

    assert result.returncode == 0, result.stderr
    after = list_files(host.home)
    assert {name: after.get(name) for name in before} == before
    written = after.keys() - before.keys()
    assert all(name.startswith("tmp/") for name in written)
    assert {Path(name).name for name in written} >= {"001.md", "book.epub"}


def test_second_run_finds_what_the_first_one_wrote(host: Host) -> None:
    build_book(host.home / "book.epub")
    arguments = ("source", "add", "book.epub", "--id", "book")
    assert run_sandbox(host, *arguments).returncode == 0

    result = run_sandbox(host, *arguments)

    assert result.returncode == 1
    assert "The source ID book is already in use" in result.stderr


def test_relative_temporary_directory_is_refused(host: Host) -> None:
    """It would mean another sandbox in every directory."""
    result = run_sandbox(host, "--help", env={"TMPDIR": "tmp"})

    assert result.returncode == 1
    assert result.stdout == ""
    assert "TMPDIR is not an absolute path: tmp" in result.stderr
    assert list((host.home / "tmp").iterdir()) == []


def test_link_in_place_of_the_sandbox_is_refused(host: Host) -> None:
    """Someone else can plant one where users share the temporary directory."""
    assert run_sandbox(host, "--help").returncode == 0
    (sandbox,) = (host.home / "tmp").iterdir()
    shutil.rmtree(sandbox)
    target = host.home / "target"
    target.mkdir()
    sandbox.symlink_to(target)

    result = run_sandbox(host, "--help")

    assert result.returncode == 1
    assert result.stdout == ""
    assert str(sandbox) in result.stderr
    assert list(target.iterdir()) == []


def test_sandbox_is_shown_on_stderr_and_closed_to_other_users(host: Host) -> None:
    result = run_sandbox(host, "--help")

    (sandbox,) = (host.home / "tmp").iterdir()
    assert result.stderr == f"Sandbox: {sandbox}\n"
    assert "Extract claims from sources" in result.stdout
    assert sandbox.stat().st_mode & 0o777 == 0o700

    sandbox.chmod(0o755)
    run_sandbox(host, "--help")
    assert sandbox.stat().st_mode & 0o777 == 0o700


def make_clone(directory: Path, exocampus: str | None) -> Path:
    """Write a clone with `exocampus` as its installed command, and return its script.

    `exocampus` is a shell script, or None when nothing is installed.
    """
    script = directory / "scripts" / "sandbox"
    script.parent.mkdir(parents=True)
    shutil.copy(SANDBOX, script)
    if exocampus is not None:
        command = directory / ".venv" / "bin" / "exocampus"
        command.parent.mkdir(parents=True)
        command.write_text(f"#!/bin/sh\n{exocampus}\n", encoding="utf-8")
        command.chmod(0o755)
    return script


def test_command_of_the_same_clone_gets_the_arguments_unchanged(host: Host) -> None:
    script = make_clone(host.home / "a clone", "printf '<%s>' \"$@\"; exit 7")

    result = run_sandbox(host, "two words", "", "*", "--id", script=script)

    assert result.stdout == "<two words><><*><--id>"
    assert result.returncode == 7


def test_terminal_is_passed_on(host: Host) -> None:
    """Prompts such as the approval screen need all three streams on the terminal."""
    script = make_clone(
        host.home / "clone",
        'test -t 0 && test -t 1 && test -t 2 && read -r key && echo "got $key"',
    )
    controller, terminal = pty.openpty()
    try:
        os.write(controller, b"yes\n")
        process = subprocess.run(
            [script],
            env=sandbox_environment(host),
            stdin=terminal,
            stdout=terminal,
            stderr=terminal,
            timeout=30,
        )
        output = os.read(controller, 4096)
    finally:
        os.close(terminal)
        os.close(controller)

    assert process.returncode == 0
    assert b"got yes" in output


def test_missing_command_is_reported_with_what_to_do(host: Host) -> None:
    script = make_clone(host.home / "clone", exocampus=None)

    result = run_sandbox(host, "--help", script=script)

    assert result.returncode == 1
    assert result.stdout == ""
    assert "uv sync" in result.stderr
    assert str((host.home / "clone").resolve()) in result.stderr
