"""Fixtures shared by the tests of the `exocampus` command."""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

EXOCAMPUS = Path(sys.executable).with_name("exocampus")


@dataclass(frozen=True)
class Host:
    """A temporary home directory in which the command runs.

    The command sees no other environment variables, so neither the
    configuration nor the data of the person running the tests can leak in.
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

    def run(
        self, *arguments: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run the installed command without a terminal and capture its output.

        `env` replaces the XDG variables. `HOME` is always the temporary home.
        """
        xdg = {
            "XDG_CONFIG_HOME": str(self.home / "xdg-config"),
            "XDG_DATA_HOME": str(self.home / "xdg-data"),
        }
        return subprocess.run(
            [EXOCAMPUS, *arguments],
            env={"HOME": str(self.home), **(xdg if env is None else env)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )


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
