"""Keeps the sources in Exogram, and a copy of each EPUB outside it."""

import contextlib
import functools
import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

import yaml

from exocampus.errors import CuratorError
from exocampus.source.source_id import is_valid_source_id

_FORMAT_VERSION = 1
_RECORD_NAME = "source.yaml"


@dataclass(frozen=True)
class SourceRecord:
    """Which EPUB a source was made from, and how its text was divided.

    `epub_sha256` is the hash of its EPUB in lowercase hexadecimal. `chapter_level`
    is the level at which the text was divided, where 1 is the outermost.
    """

    source_id: str
    epub_sha256: str
    chapter_level: int


class SourceStore:
    """The sources in the Exogram at `exogram`, each in `texts/<source ID>/`.

    The copy of each EPUB is `sources/<source ID>.epub` in `data_directory`,
    which need not exist yet. Only one run at a time may use a store.

    Creating a store puts back the text that an interrupted run was replacing, and
    raises `CuratorError` when it cannot.
    """

    def __init__(self, exogram: Path, data_directory: Path) -> None:
        self._texts = exogram / "texts"
        self._epubs = data_directory / "sources"
        # Inside Exogram, because a rename cannot cross file systems.
        self._temporary = exogram / ".exocampus-tmp"
        self._new = self._temporary / "new"
        # Holds the text being replaced, under its source ID.
        self._old = self._temporary / "old"
        self._clean_up()

    def find_conflict(self, source_id: str, epub: bytes) -> Path | None:
        """Return what already uses `source_id`, or `None` if `epub` can have it.

        That is the directory of a source made from a different EPUB, or else the
        copy of a different EPUB. Raises `CuratorError` when it cannot tell.
        """
        directory = self._texts / source_id
        if directory.exists() and _read_record(directory).epub_sha256 != _hash(epub):
            return directory
        kept = self._epubs / f"{source_id}.epub"
        try:
            return kept if kept.exists() and kept.read_bytes() != epub else None
        except OSError as error:
            raise CuratorError(
                f"The EPUB kept at {kept} cannot be read: {error}\n"
                "Correct the cause and run the command again."
            ) from error

    def find_by_epub(self, epub: bytes) -> SourceRecord | None:
        """Return the record of the source made from `epub`, or `None`.

        Raises `CuratorError` when any source has no readable record, because it may
        be the one made from `epub`.
        """
        digest = _hash(epub)
        records = [
            _read_record(directory)
            for directory in sorted(self._texts.glob("*/"))
            if is_valid_source_id(directory.name)
        ]
        return next((each for each in records if each.epub_sha256 == digest), None)

    def check_id_is_free(self, source_id: str, epub: bytes) -> None:
        """Raise `CuratorError` when `epub` cannot have the ID `source_id`."""
        conflict = self.find_conflict(source_id, epub)
        if conflict is None:
            return
        if conflict.parent == self._texts:
            raise CuratorError(
                f"The source ID {source_id} is already in use: {conflict} "
                "was made from a different EPUB.\n"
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
        """Write a source, keep a copy of `epub`, and return the source's directory.

        `source_id` must be valid. `epub` is the content of the EPUB file.
        `markdown_files` maps file names to contents. They replace everything in the
        directory of a source that was made from the same EPUB.
        Raises `CuratorError` when a different EPUB uses the ID, and when something
        cannot be written. Exogram is then as it was, unless the error says where
        the old text is instead. The copy of the EPUB may have been kept.
        """
        self.check_id_is_free(source_id, epub)
        directory = self._texts / source_id
        record = {
            "format_version": _FORMAT_VERSION,
            "epub_sha256": _hash(epub),
            "language": language,
            "chapter_level": chapter_level,
        }
        files = {_RECORD_NAME: yaml.safe_dump(record, sort_keys=False)}
        try:
            self._new.mkdir(parents=True)
            self._old.mkdir()
            for name, content in (files | markdown_files).items():
                (self._new / name).write_text(content, encoding="utf-8", newline="\n")
            self._keep_epub(source_id, epub)
            self._texts.mkdir(exist_ok=True)
            if directory.exists():
                directory.rename(self._old / source_id)
            self._new.rename(directory)
        except OSError as error:
            raise CuratorError(
                f"The text cannot be written to {directory}: {error}\n"
                "Correct the cause and run the command again."
            ) from error
        finally:
            self._clean_up()
        return directory

    def _clean_up(self) -> None:
        """Delete the temporary files, after putting back a text without successor.

        Raises `CuratorError`, and deletes nothing, when it cannot put the text back.
        """
        for old in self._old.glob("*/"):
            directory = self._texts / old.name
            if directory.exists():
                continue
            try:
                old.rename(directory)
            except OSError as error:
                raise CuratorError(
                    f"The text of {old.name} was being replaced and cannot be put "
                    f"back: {error}\n"
                    f"It is now at {old}\n"
                    "Do not delete it. Correct the cause and run the command again, "
                    f"which moves it to {directory}"
                ) from error
        # Under another name, a text that is only partly deleted is never put back.
        trash = self._temporary / "trash"
        shutil.rmtree(trash, ignore_errors=True)
        with contextlib.suppress(OSError):
            self._old.rename(trash)
        # Files that stay do no harm: the next run that writes a source reports them.
        shutil.rmtree(self._temporary, ignore_errors=True)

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


@functools.lru_cache(maxsize=1)  # One run handles one EPUB.
def _hash(epub: bytes) -> str:
    return hashlib.sha256(epub).hexdigest()


def _read_record(directory: Path) -> SourceRecord:
    """Return the record in the directory of a source.

    Raises `CuratorError` when there is none, or none that this version can read.
    """
    record_file = directory / _RECORD_NAME
    try:
        match yaml.safe_load(record_file.read_bytes()):
            case {
                "format_version": version,
                "epub_sha256": str(digest),
                "chapter_level": int(level),
            } if version == _FORMAT_VERSION:
                return SourceRecord(directory.name, digest, level)
        raise ValueError("it is not a record that this version of exocampus writes")
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise CuratorError(
            f"{record_file} cannot be read: {error}\n"
            "Without it, the tool cannot tell which book the directory holds, so "
            "nothing was changed. Restore the file, update exocampus if a later "
            "version wrote it, or delete the directory."
        ) from error
