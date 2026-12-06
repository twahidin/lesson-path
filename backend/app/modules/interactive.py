"""The interactive step: one HTML page the teacher uploads (`services/interactives`), run in a
sandboxed frame on the student's device. What the page reports is kept per student by
`services/step_states`; the dashboard's cells and this module's summary read it."""

import re
from typing import Any

from app.modules.base import Cell, LessonContext

MAX_NAME = 120
UPLOAD = "Upload the interactive's HTML file"
_SHA = re.compile(r"[0-9a-f]{64}")


def _is_sha(v: Any) -> bool:
    return isinstance(v, str) and _SHA.fullmatch(v) is not None


class InteractiveModule:
    type = "interactive"
    label = "Interactive"
    tracks_activity = True
    stuck_needs_report = True

    def validate(self, settings: dict[str, Any], ctx: LessonContext) -> dict[str, Any]:
        """`{file, name}`: `file` is the sha of a stored `text/html` file; `name` (the uploaded
        file's name, shown to the teacher) is trimmed, 1 to 120 characters."""
        if not isinstance(settings, dict):
            raise ValueError(UPLOAD)
        file = settings.get("file")
        if not _is_sha(file) or ctx.file_mime(file) != "text/html":
            raise ValueError(UPLOAD)
        name = settings.get("name")
        name = name.strip() if isinstance(name, str) else ""
        if not 1 <= len(name) <= MAX_NAME:
            raise ValueError(f"The interactive's name must be 1 to {MAX_NAME} characters")
        return {"file": file, "name": name}

    def problem(self, settings: dict[str, Any], ctx: LessonContext, number: int) -> str | None:
        file = settings.get("file")
        if not _is_sha(file) or ctx.file_mime(file) != "text/html":
            return f"Step {number}'s interactive file is missing"
        return None

    def summary(self, cells: list[Cell], students: int) -> dict[str, Any]:
        """`done`: students who completed it; `mean_score_pct`: the mean of each scored
        student's last score as a whole percentage (halves rounded up), None when nobody has
        a score."""
        fractions = [
            c["score"] / c["max"] for c in cells if c["score"] is not None and c["max"]
        ]
        mean = None
        if fractions:
            mean = int(100 * sum(fractions) / len(fractions) + 0.5)
        return {
            "done": sum(1 for c in cells if c["status"] == "done"),
            "of": students,
            "mean_score_pct": mean,
        }

    # The teacher's detail panel. `step_states` imports this module, so it is imported late.

    def detail(self, run_id: int, step_id: int) -> dict[str, Any]:
        from app.services import step_states

        return step_states.detail(run_id, step_id)

    def student_events(self, run_id: int, step_id: int, student_id: int) -> list[dict[str, Any]]:
        from app.services import step_states

        return step_states.student_events(run_id, step_id, student_id)
