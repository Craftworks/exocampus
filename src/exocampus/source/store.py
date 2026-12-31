"""Keeps the sources in Exogram."""

from pathlib import Path

import yaml

from exocampus.errors import CuratorError

_FORMAT_VERSION = 1


class SourceStore:
    """The sources in the Exogram at `exogram`, each in `texts/<source ID>/`."""

    def __init__(self, exogram: Path) -> None:
        self._texts = exogram / "texts"

    def save(
        self,
        source_id: str,
        *,
        epub_sha256: str,
        language: str,
        chapter_level: int,
        markdown_files: dict[str, str],
    ) -> Path:
        """Write a new source and return its directory.

        `source_id` must be valid. `markdown_files` maps file names to contents.
        Raises `CuratorError`, having written nothing, when the ID is in use, and
        when the files cannot be written, which can leave some of them behind.
        """
        directory = self._texts / source_id
        try:
            directory.mkdir(parents=True)
        except FileExistsError as error:
            raise CuratorError(
                f"The source ID {source_id} is already in use: {directory} exists.\n"
                "Give another ID with --id."
            ) from error
        except OSError as error:
            raise self._write_error(directory, error) from error
        record = {
            "format_version": _FORMAT_VERSION,
            "epub_sha256": epub_sha256,
            "language": language,
            "chapter_level": chapter_level,
        }
        files = {"source.yaml": yaml.safe_dump(record, sort_keys=False)}
        try:
            for name, content in (files | markdown_files).items():
                (directory / name).write_text(content, encoding="utf-8", newline="\n")
        except OSError as error:
            raise self._write_error(directory, error) from error
        return directory

    @staticmethod
    def _write_error(directory: Path, error: OSError) -> CuratorError:
        return CuratorError(
            f"The text cannot be written: {error}\n"
            f"Correct the cause, and delete {directory} if it exists "
            "before you run the command again."
        )
