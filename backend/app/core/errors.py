"""Errors that cross layers. A service raises one; the app answers it the same way everywhere."""


class Blocked(Exception):
    """The action is refused for a reason the user can act on. Answered 409 `{"detail": reason}`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class UserFacingError(Exception):
    """A failure whose message is safe and useful to show the teacher as it stands.

    A background job's `work` may raise this (or a subclass, such as Task 7's `ConvertError`);
    `services.jobs` stores its `message` as the job's error. Any other exception is logged with
    its traceback and the job gets a generic message, so internals never reach the browser."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
