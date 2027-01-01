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
    which need not exist yet. Only one run at a time may save a source.
    """

    def __init__(self, exogram: Path, data_directory: Path) -> None:
        self._texts = exogram / "texts"
        self._epubs = data_directory / "sources"
        # Inside Exogram, because a rename cannot cross file systems.
        self._staging = exogram / ".exocampus-tmp"

    def find_conflict(self, source_id: str, epub: bytes) -> Path | None:
        """Return what already uses `source_id`, or `None` if `epub` can have it.

        That is the directory of a source, or else the copy of a different EPUB.
        """
        directory = self._texts / source_id
        if directory.exists():
            return directory
        kept = self._epubs / f"{source_id}.epub"
        try:
            return kept if kept.exists() and kept.read_bytes() != epub else None
        except OSError as error:
            raise CuratorError(
                f"The EPUB kept at {kept} cannot be read: {error}\n"
                "Correct the cause and run the command again."
            ) from error

    def find_by_epub(self, epub: bytes) -> Path | None:
        """Return the directory of the source made from `epub`, or `None`.

        Raises `CuratorError` when a `source.yaml` cannot be read, because it may be
        the one of `epub`.
        """
        digest = hashlib.sha256(epub).hexdigest()
        for record_file in self._texts.glob("*/source.yaml"):
            try:
                record = yaml.safe_load(record_file.read_bytes())
                if not isinstance(record, dict):
                    raise ValueError("it holds no keys")
            except (OSError, yaml.YAMLError, ValueError) as error:
                raise CuratorError(
                    f"{record_file} cannot be read: {error}\n"
                    "It may belong to the same EPUB, so nothing was written. Restore "
                    "the file, or delete its directory."
                ) from error
            if record.get("epub_sha256") == digest:
                return record_file.parent
        return None

    def check_id_is_free(self, source_id: str, epub: bytes) -> None:
        """Raise `CuratorError` when `epub` cannot have the ID `source_id`."""
        conflict = self.find_conflict(source_id, epub)
        if conflict is None:
            return
        if conflict.parent == self._texts:
            raise CuratorError(
                f"The source ID {source_id} is already in use: {conflict} exists.\n"
                "Give another ID with --id."
            )
        raise CuratorError(
            f"A different EPUB is already kept at {conflict}\n"
            "It may be the only copy, so nothing was changed. Give another "
            "ID with --id, or move that file away."
        )

    def save(
        self,
        source_id: str,
        *,
        epub: bytes,
        language: str,
        chapter_level: int,
        markdown_files: dict[str, str],
    ) -> Path:
        """Write a new source, keep a copy of `epub`, and return its directory.

        `source_id` must be valid. `epub` is the content of the EPUB file.
        `markdown_files` maps file names to contents.
        Raises `CuratorError` when the ID is in use, when a different EPUB is kept
        under it, and when something cannot be written. The source is then not in
        Exogram, but the copy of the EPUB may have been kept.
        """
        self.check_id_is_free(source_id, epub)
        directory = self._texts / source_id
        record = {
            "format_version": _FORMAT_VERSION,
            "epub_sha256": hashlib.sha256(epub).hexdigest(),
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
            self._keep_epub(source_id, epub)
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

    def _keep_epub(self, source_id: str, epub: bytes) -> None:
        """Write the copy, unless one is kept: it is then the same EPUB."""
        kept = self._epubs / f"{source_id}.epub"
        # A copy cut short under the final name would pass for a different EPUB.
        partial = self._epubs / ".partial"
        try:
            self._epubs.mkdir(parents=True, exist_ok=True)
            try:
                if not kept.exists():
                    partial.write_bytes(epub)
                    partial.replace(kept)
            finally:
                partial.unlink(missing_ok=True)
        except OSError as error:
            raise CuratorError(
                f"The EPUB cannot be copied to {kept}: {error}\n"
                "Correct the cause and run the command again."
            ) from error
