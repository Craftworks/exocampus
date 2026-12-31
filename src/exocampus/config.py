"""The curator's configuration, and where the tool keeps its files."""

import os
import tomllib
from pathlib import Path

from exocampus.errors import CuratorError


def load_config() -> Path:
    """Return the location of Exogram: an absolute path to an existing directory.

    Raises `CuratorError`, which tells the curator what to write and where, when
    the location is not configured or cannot be used.
    """
    config_file = _find_directory("XDG_CONFIG_HOME", ".config") / "config.toml"
    try:
        config = tomllib.loads(config_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise CuratorError(
            f"The configuration file cannot be read: {error}\nCorrect {config_file}"
        ) from error

    if "exogram_path" not in config:
        raise CuratorError(
            "The location of Exogram is not configured.\n"
            f"Write this line to {config_file}, with the path of your Exogram:\n\n"
            'exogram_path = "/path/to/exogram"'
        )
    value = config["exogram_path"]
    if not isinstance(value, str) or not os.path.isabs(os.path.expanduser(value)):
        raise CuratorError(
            f"exogram_path must be an absolute path in quotes, not {value!r}.\n"
            f"Correct it in {config_file}"
        )
    exogram = Path(os.path.expanduser(value))
    if not exogram.is_dir():
        raise CuratorError(
            f"There is no directory at {exogram}\n"
            f"Create or clone Exogram there, or correct exogram_path in {config_file}"
        )
    return exogram


def find_data_directory() -> Path:
    """Return where the tool keeps files that the curator needs outside Exogram.

    The path is absolute. The directory may not exist yet.
    """
    return _find_directory("XDG_DATA_HOME", ".local/share")


def _find_directory(variable: str, default: str) -> Path:
    """The XDG specification says to ignore a value that is empty or relative."""
    configured = os.environ.get(variable, "")
    base = Path(configured) if os.path.isabs(configured) else Path.home() / default
    return base / "exocampus"
