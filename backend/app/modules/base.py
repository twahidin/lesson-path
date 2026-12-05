"""What every step type must provide. The registry in `app.modules` is the one place a type is
defined; nothing else in the app switches on a type name."""

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class LessonContext:
    """What a step's settings are checked against. `slide_count` is None unless the lesson has a
    deck that is ready."""

    slide_count: int | None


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

    def summary(self, statuses: list[str], students: int) -> dict[str, Any]:
        """The dashboard's live summary for this step from each student's status."""
        ...
