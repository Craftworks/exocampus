"""Fixtures shared by the tests of the `exocampus` command."""

import json
import os
import pty
import re
import select
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict
from unittest import mock

import pytest
import yaml
from typer.testing import CliRunner

from exocampus.main import app

EXOCAMPUS = Path(sys.executable).with_name("exocampus")

# What the screen ends with when the command asks for a line of input.
PROMPT = re.compile(rb"(^|\n)(>|Chapter level \(1-\d+\):) \Z")

FAKE_CLAUDE = """#!{python}
import json, os, sys, time
call = {{"process_id": os.getpid(), "arguments": sys.argv[1:], "input": sys.stdin.buffer.read().decode()}}
with open({calls!r}, "a") as calls:
    print(json.dumps(call), file=calls)
time.sleep({seconds})
sys.stdout.buffer.write({answer!r})
sys.exit({status})
"""


class ClaudeCall(TypedDict):
    """A run of a fake `claude`: its arguments and its whole stdin."""

    process_id: int
    arguments: list[str]
    input: str


@dataclass(frozen=True)
class Host:
    """A temporary home directory in which the command runs.

    The command sees no other environment variables, so neither the
    configuration nor the data of the person running the tests can leak in.
    The only program in its `PATH` is the fake `claude`, if a test installs one.
    """

    home: Path

    @property
    def config_file(self) -> Path:
        """Where the command looks for its configuration when `run` gets no `env`."""
        return self.home / "xdg-config" / "exocampus" / "config.toml"

    def write_config(self, text: str) -> None:
        """Write the configuration file, creating its directory."""
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        self.config_file.write_text(text, encoding="utf-8")

    @property
    def programs(self) -> Path:
        """The only directory in the `PATH` of the command."""
        return self.home / "bin"

    def install_claude(
        self, answer: str | bytes = "", *, status: int = 0, seconds: int = 0
    ) -> None:
        """Install a fake `claude` that waits, prints `answer` and exits."""
        self.programs.mkdir(exist_ok=True)
        claude = self.programs / "claude"
        claude.write_text(
            FAKE_CLAUDE.format(
                python=sys.executable,
                calls=str(self._claude_calls),
                seconds=seconds,
                answer=answer.encode() if isinstance(answer, str) else answer,
                status=status,
            ),
            encoding="utf-8",
        )
        claude.chmod(0o755)

    def read_claude_calls(self) -> list[ClaudeCall]:
        """Return the calls that the fake `claude` has received, oldest first."""
        if not self._claude_calls.exists():
            return []
        lines = self._claude_calls.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def wait_for_claude_call(self) -> ClaudeCall:
        """Return the first call of the fake `claude`, which must come soon."""
        deadline = time.monotonic() + 10
        while not (calls := self.read_claude_calls()):
            assert time.monotonic() < deadline, "claude was not called"
            time.sleep(0.01)
        return calls[0]

    @property
    def _claude_calls(self) -> Path:
        return self.home / "claude-calls.jsonl"

    def run(
        self, *arguments: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run the command in the test process, without a terminal or any input.

        `env` replaces the XDG variables. `HOME` and `PATH` stay as they are.
        An exception that the command does not handle is a bug, and is raised here.
        """
        with mock.patch.dict(os.environ, self._environment(env), clear=True):
            result = CliRunner().invoke(
                app, arguments, catch_exceptions=False, prog_name="exocampus"
            )
        return subprocess.CompletedProcess(
            arguments, result.exit_code, result.stdout, result.stderr
        )

    def run_installed(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        """Run the installed command as `run` does, but in a process of its own.

        It is much slower, so use it only to check the process itself.
        """
        return subprocess.run(
            [EXOCAMPUS, *arguments],
            env=self._environment(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def run_in_terminal(
        self,
        *arguments: str,
        typed: str,
        typed_while_waiting: str = "",
        before_typing: Callable[[], object] = lambda: None,
    ) -> subprocess.CompletedProcess[str]:
        """Run the installed command in a terminal in which the curator types `typed`.

        Each line of it is typed when the command asks for input, after a call of
        `before_typing`.
        `typed_while_waiting` is typed when the command starts to wait for the model.
        `stderr` of the result is what the terminal shows, including what is typed.
        `stdout` goes to a pipe instead, so that a test can tell the two apart.
        Fails when the command waits for more input than `typed`.
        """
        lines = typed.splitlines(keepends=True)
        terminal, command_side = pty.openpty()
        try:
            with subprocess.Popen(
                [EXOCAMPUS, *arguments],
                # A dumb terminal gets no colours, which would be in the way here.
                env={**self._environment(), "TERM": "dumb"},
                stdin=command_side,
                stdout=subprocess.PIPE,
                stderr=command_side,
                text=True,
            ) as process:
                os.close(command_side)
                shown = b""
                while part := _read_terminal(terminal):
                    shown += part
                    if lines and PROMPT.search(shown):
                        try:
                            before_typing()
                        except BaseException:
                            process.kill()  # Or leaving the block waits for it.
                            raise
                        os.write(terminal, lines.pop(0).encode())
                    elif typed_while_waiting and b"Waiting for " in shown:
                        os.write(terminal, typed_while_waiting.encode())
                        typed_while_waiting = ""
                if process.poll() is None and not _ends_soon(process):
                    process.kill()
                    pytest.fail(f"The command did not end:\n{shown.decode()}")
                stdout, _ = process.communicate()
        finally:
            os.close(terminal)
        return subprocess.CompletedProcess(
            process.args,
            process.returncode,
            stdout,
            shown.decode().replace("\r\n", "\n"),
        )

    def _environment(self, xdg: dict[str, str] | None = None) -> dict[str, str]:
        """Return `HOME`, `PATH` and the XDG variables, or `xdg` instead of these."""
        if xdg is None:
            xdg = {
                "XDG_CONFIG_HOME": str(self.home / "xdg-config"),
                "XDG_DATA_HOME": str(self.home / "xdg-data"),
            }
        return {"HOME": str(self.home), "PATH": str(self.programs), **xdg}


def list_files(directory: Path) -> dict[str, bytes]:
    """Map the path of every file below `directory` to its content."""
    return {
        str(file.relative_to(directory)): file.read_bytes()
        for file in directory.rglob("*")
        if file.is_file()
    }


def read_record(exogram: Path, source_id: str) -> dict[str, object]:
    """Return the content of the `source.yaml` of a source."""
    record = yaml.safe_load(
        (exogram / "texts" / source_id / "source.yaml").read_bytes()
    )
    assert isinstance(record, dict)
    return record


def _read_terminal(terminal: int) -> bytes:
    """Return the next output, or nothing at its end or after 10 silent seconds."""
    if not select.select([terminal], [], [], 10)[0]:
        return b""
    try:
        return os.read(terminal, 65536)
    except OSError:  # Linux reports the end of the output as an error.
        return b""


def _ends_soon(process: subprocess.Popen[str]) -> bool:
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        return False
    return True


@pytest.fixture
def host(tmp_path: Path) -> Host:
    """A host on which nothing is configured yet."""
    return Host(home=tmp_path)


@pytest.fixture
def exogram(host: Host) -> Path:
    """An empty Exogram that the host is configured to use."""
    directory = host.home / "exogram"
    directory.mkdir()
    host.write_config(f'exogram_path = "{directory}"\n')
    return directory
