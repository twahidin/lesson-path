"""Errors that cross layers. A service raises one; the app answers it the same way everywhere."""


class Blocked(Exception):
    """The action is refused for a reason the user can act on. Answered 409 `{"detail": reason}`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
