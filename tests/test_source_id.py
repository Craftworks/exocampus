"""Tests of the rules for source IDs."""

import pytest

from exocampus.source.source_id import is_valid_source_id, propose_source_id


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Quiet Review: A Guide, Second Edition", "quiet-review"),
        ("Quiet Review", "quiet-review"),
        ("  Quiet \n Review ", "quiet-review"),
        # Subtitles
        ("Quiet Review - A Guide", "quiet-review"),
        ("Quiet Review – A Guide", "quiet-review"),
        ("Quiet Review—A Guide", "quiet-review"),
        ("Quiet Review：静かな読み方", "quiet-review"),
        ("Self-Made Paper", "self-made-paper"),
        ("The 1:1 Meeting", "the-1-1-meeting"),
        # Edition wording
        ("Quiet Review, Second Edition", "quiet-review"),
        ("Quiet Review, 2nd Edition: A Guide", "quiet-review"),
        ("Quiet Review (3rd ed.)", "quiet-review"),
        ("Quiet Review, Revised and Updated Edition", "quiet-review"),
        ("Quiet Review Second Edition", "quiet-review"),
        ("Quiet Review, The Second Edition", "quiet-review"),
        ("Quiet Review (Twentieth Anniversary Edition)", "quiet-review"),
        ("Quiet Review, Revised, Expanded Edition", "quiet-review"),
        ("The Second Edition of Paper", "the-second-edition-of-paper"),
        ("Unedited", "unedited"),
        # Symbols
        ("The Gardener’s Guide", "the-gardeners-guide"),
        ("Ink & Paper, Inc.", "ink-paper-inc"),
        ("100 Folds", "100-folds"),
        # No ID can be made without leaving out or rewriting letters.
        ("静かなレビュー", None),
        ("静かなレビュー Quiet Review", None),
        ("Café Stories", None),
        ("Cafe\N{COMBINING ACUTE ACCENT} Stories", None),
        ("", None),
        ("!?", None),
        ("Second Edition", None),
    ],
)
def test_id_is_proposed_from_the_title(title: str, expected: str | None) -> None:
    assert propose_source_id(title) == expected
    assert expected is None or is_valid_source_id(expected)
