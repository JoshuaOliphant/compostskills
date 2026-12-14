"""Exit codes and the refusal every command raises when it won't do what was asked."""

OK = 0
REFUSED = 1
PARTIAL = 2


class Refusal(Exception):
    """A command refused: the message says why, in words a person can act on. Exits 1."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
