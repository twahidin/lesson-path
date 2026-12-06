"""The slides step: shows a range of the lesson's deck."""

from typing import Any

from app.modules.base import Cell, LessonContext


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class SlidesModule:
    type = "slides"
    label = "Slides"
    tracks_activity = False
    stuck_needs_report = False

    def validate(self, settings: dict[str, Any], ctx: LessonContext) -> dict[str, Any]:
        if ctx.slide_count is None:
            raise ValueError("Upload the slides first")
        if not isinstance(settings, dict):
            raise ValueError("This step needs its slide range")
        first, last = settings.get("first"), settings.get("last")
        if not _is_int(first) or not _is_int(last):
            raise ValueError("Choose the first and last slide")
        if not 1 <= first <= last <= ctx.slide_count:
            raise ValueError(
                f"Choose slides from 1 to {ctx.slide_count}, with the first not after the last"
            )
        return {"first": first, "last": last}

    def problem(self, settings: dict[str, Any], ctx: LessonContext, number: int) -> str | None:
        if ctx.slide_count is None:
            return f"Step {number} shows slides, but the deck isn't ready"
        first, last = settings.get("first"), settings.get("last")
        if not _is_int(first) or not _is_int(last):
            return f"Step {number} has no slide range"
        if last > ctx.slide_count:
            rng = str(first) if first == last else f"{first}–{last}"
            plural = "slide" if first == last else "slides"
            return f"Step {number} shows {plural} {rng}, but the deck has {ctx.slide_count}"
        return None

    def summary(self, cells: list[Cell], students: int) -> dict[str, Any]:
        """`viewed`: students who have reached the step (any status but "not_started")."""
        return {"viewed": sum(1 for c in cells if c["status"] != "not_started"), "of": students}
