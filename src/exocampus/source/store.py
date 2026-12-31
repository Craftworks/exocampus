"""Keeps the sources in Exogram, and a copy of each EPUB outside it."""

import hashlib
import shutil
from pathlib import Path

import yaml

from exocampus.errors import CuratorError

_FORMAT_VERSION = 1


class SourceStore:
    """The sources in the Exogram at `exogram`, each in `texts/<source ID>/`.

    The copy of each EPUB is `sources/<source ID>.epub` in `data_directory`,
    which need not exist yet.
    """

    def __init__(self, exogram: Path, data_directory: Path) -> None:
        self._texts = exogram / "texts"
        self._epubs = data_directory / "sources"
        # Inside Exogram, because a rename cannot cross file systems.
        self._staging = exogram / ".exocampus-tmp"

    def save(
        self,
        source_id: str,
        *,
        epub: Path,
        epub_sha256: str,
        language: str,
        chapter_level: int,
        markdown_files: dict[str, str],
    ) -> Path:
        """Write a new source, keep a copy of `epub`, and return its directory.

        `source_id` must be valid. `epub_sha256` is the hexadecimal hash of
        `epub`. `markdown_files` maps file names to contents.
        Raises `CuratorError` when the ID is in use, when a different EPUB is kept
        under it, and when something cannot be written. The source is then not in
        Exogram, but the copy of the EPUB may have been kept.
        """
        directory = self._texts / source_id
        if directory.exists():
            raise CuratorError(
                f"The source ID {source_id} is already in use: {directory} exists.\n"
                "Give another ID with --id."
            )
        record = {
            "format_version": _FORMAT_VERSION,
            "epub_sha256": epub_sha256,
            "language": language,
            "chapter_level": chapter_level,
        }
        files = {"source.yaml": yaml.safe_dump(record, sort_keys=False)}
        try:
            # An interrupted run, also one for another source, leaves it behind.
            if self._staging.exists():
                shutil.rmtree(self._staging)
            self._staging.mkdir()
            for name, content in (files | markdown_files).items():
                (self._staging / name).write_text(
                    content, encoding="utf-8", newline="\n"
                )
            self._keep_epub(source_id, epub, epub_sha256)
            self._texts.mkdir(exist_ok=True)
            self._staging.rename(directory)
        except OSError as error:
            raise CuratorError(
                f"The text cannot be written to {directory}: {error}\n"
                "Correct the cause and run the command again."
            ) from error
        finally:
            shutil.rmtree(self._staging, ignore_errors=True)
        return directory

    def _keep_epub(self, source_id: str, epub: Path, epub_sha256: str) -> None:
        """Copy `epub`, unless the same EPUB is already kept under this ID."""
        kept = self._epubs / f"{source_id}.epub"
        # A copy cut short under the final name would pass for a different EPUB.
        partial = self._epubs / ".partial"
        try:
            self._epubs.mkdir(parents=True, exist_ok=True)
            try:
                if not kept.exists():
                    shutil.copyfile(epub, partial)
                    partial.replace(kept)
                elif hashlib.sha256(kept.read_bytes()).hexdigest() != epub_sha256:
                    raise CuratorError(
                        f"A different EPUB is already stored at {kept}\n"
                        "It may be the only copy, so nothing was changed. Give another "
                        "ID with --id, or move that file away."
                    )
            finally:
                partial.unlink(missing_ok=True)
        except OSError as error:
            raise CuratorError(
                f"The EPUB cannot be copied to {kept}: {error}\n"
                "Correct the cause and run the command again."
            ) from error
