"""The rules for source IDs."""

import re
import unicodedata

# A plain hyphen or colon can also be part of a word, as in "Self-Made" or "1:1".
_SUBTITLE = re.compile(r"(?::\s|：|\s[-–]\s|—).*", re.DOTALL)
_EDITION_WORD = (
    r"(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth"
    r"|\d+(?:st|nd|rd|th)|new|revised|updated|expanded|anniversary)"
)
# After a comma or bracket, the whole phrase is about the edition. Without one, only
# known words are, because the others can belong to the title.
_EDITION = re.compile(
    rf"(?:[,(\[][^,(\[]*|\b{_EDITION_WORD}(?:(?:,|\s|&|\band\b)+{_EDITION_WORD})*\s+)"
    r"\b(?:edition|ed\.?)\W*$",
    re.IGNORECASE,
)


def is_valid_source_id(text: str) -> bool:
    """Tell whether `text` consists of lowercase ASCII letters, digits and hyphens.

    An ID is permanent and names a directory, so it stays within characters that
    are safe in every file system and URL. An empty text is not an ID.
    """
    return re.fullmatch(r"[a-z0-9-]+", text) is not None


def propose_source_id(title: str) -> str | None:
    """Return a valid source ID made from the title of a book.

    The ID leaves out the subtitle and the wording of the edition, and joins the
    words with hyphens. Returns `None` when the rest holds no letters or digits, or
    any outside ASCII: romanizing or dropping them could misread the title.
    """
    name = _SUBTITLE.sub("", unicodedata.normalize("NFC", title))
    name = _EDITION.sub("", name)
    if any(character.isalnum() and not character.isascii() for character in name):
        return None
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", name.lower()))
    return "-".join(words) or None
