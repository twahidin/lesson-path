"""What every step type must provide. The registry in `app.modules` is the one place a type is
defined; nothing else in the app switches on a type name."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypedDict


def _no_files(_: str) -> str | None:
    return None


@dataclass(frozen=True)
class LessonContext:
    """What a step's settings are checked against. `slide_count` is None unless the lesson has a
    deck that is ready. `file_mime(sha)` is a stored file's type, or None when there is no such
    file (`lessons._context` passes `files.mime_of`)."""

    slide_count: int | None
    file_mime: Callable[[str], str | None] = _no_files


Status = Literal["not_started", "opened", "in_progress", "done"]


class Cell(TypedDict):
    """One student's cell for one step on the dashboard. `progress` is 0 to 1; `score` and
    `max` are the last score reported; `seconds` is the time the step was on the student's
    screen, as reported. A step type that reports nothing has only `status`, the rest empty."""

    status: Status
    progress: float | None
    score: float | None
    max: float | None
    seconds: int


class Module(Protocol):
    type: str
    label: str
    tracks_activity: bool

    def validate(self, settings: dict[str, Any], ctx: LessonContext) -> dict[str, Any]:
        """The cleaned settings, or `ValueError` with a message fit to show the teacher."""
        ...

    def problem(self, settings: dict[str, Any], ctx: LessonContext, number: int) -> str | None:
        """A sentence for the lesson's problem list when saved settings no longer fit the
        lesson (a deck re-uploaded with fewer slides), else None. `number` is the step's 1-based
        number as the teacher sees it."""
        ...

    def summary(self, cells: list[Cell], students: int) -> dict[str, Any]:
        """The dashboard's live summary for this step from each student's cell."""
        ...
