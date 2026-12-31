"""The rules for source IDs."""

import re


def is_valid_source_id(text: str) -> bool:
    """Tell whether `text` consists of lowercase ASCII letters, digits and hyphens.

    An ID is permanent and names a directory, so it stays within characters that
    are safe in every file system and URL. An empty text is not an ID.
    """
    return re.fullmatch(r"[a-z0-9-]+", text) is not None
