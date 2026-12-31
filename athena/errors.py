"""Errors that are safe to show to the person who ran a command."""


class AthenaError(Exception):
    """Something the user can fix. The message is shown to them as is."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
