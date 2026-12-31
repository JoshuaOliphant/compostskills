"""Exit codes, the refusal every command raises when it won't do what was asked, and the line
a person reads when the computer itself stops a command (a folder they can't write, a full disk)."""

import errno

from compostskills.files import shown_path

OK = 0
REFUSED = 1
PARTIAL = 2
READER_GONE = 141  # what a shell reports for `git log | head`: 128 and SIGPIPE, 13


class Refusal(Exception):
    """A command refused: the message says why, in words a person can act on. Exits 1."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


_ADVICE = {
    errno.EACCES: "Check that you can read and write {there}, then try again.",
    errno.EPERM: "Check that you can read and write {there}, then try again.",
    errno.EROFS: "{It} can only be read. Use a place that can be written, then try again.",
    errno.ENOSPC: "Free some space{on_it}, then try again.",
    errno.EDQUOT: "Free some space{on_it}, then try again.",
}


def stopped_by_the_computer(error: OSError) -> bool:
    """A refusal by the computer itself (no permission, no space): anything else is a bug."""
    return error.errno in _ADVICE


def describe(error: OSError) -> str:
    """One line for a person: what couldn't be used, why, and what to check.

    `error` is one the computer stopped (`stopped_by_the_computer`).
    """
    why = (error.strerror or str(error)).strip()
    why = why[:1].lower() + why[1:]
    if error.filename:
        where = f"Can't use {shown_path(str(error.filename))}: {why}."
    else:
        where = f"compostskills stopped: {why}."
    assert error.errno is not None
    advice = _ADVICE[error.errno]
    words = (
        {"there": "there", "It": "That place", "on_it": " there"}
        if error.filename
        else {"there": "where compostskills keeps its files", "It": "The disk", "on_it": ""}
    )
    return f"{where} {advice.format(**words)}"
