"""Errors that the curator can act on."""


class CuratorError(Exception):
    """Stops the command and tells the curator why.

    The message is shown as it is, so it says what went wrong, where, and what
    to do next. Any other exception is a bug in the tool.
    """
