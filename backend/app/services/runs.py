"""Runs: one class doing one lesson, led by the teacher. The teacher's moves are the only thing
that changes where the class is, except inside a stretch, where students pace themselves.

Every write bumps `runs.rev` exactly once, in its own transaction, so the revision-keyed
snapshot cache never needs invalidating. A refused write (Blocked, ValueError) bumps nothing."""

import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, Literal

from app import db
from app.core.errors import Blocked
from app.services import classes, lessons

ENDED = "This lesson has ended"
MOVED_ON = "The lesson has already moved on"
# A student's last write can land just after the gate it was typed under closed: a run that
# ended, or answers that were released, still take writes for this many seconds.
GRACE_S = 10


def _slide_range(step: Mapping[str, Any]) -> tuple[int, int] | None:
    """The deck indices (inclusive) a slides step shows, else None."""
    if step["type"] != "slides":
        return None
    return step["settings"]["first"] - 1, step["settings"]["last"] - 1


def bump(conn: sqlite3.Connection, run_id: int) -> None:
    """Raise the run's revision by one on the caller's write transaction."""
    cur = conn.execute("UPDATE runs SET rev = rev + 1 WHERE id = ?", (run_id,))
    if cur.rowcount == 0:
        raise LookupError(f"run {run_id} does not exist")


def live_row(conn: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    """The run's row on the caller's write transaction. LookupError when it does not exist,
    Blocked when it has ended."""
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise LookupError(f"run {run_id} does not exist")
    if row["status"] != "live":
        raise Blocked(ENDED)
    return row


def _gate(
    conn: sqlite3.Connection, lesson_id: int, class_id: int, class_name: str
) -> list[dict[str, Any]]:
    """The refusals a run must pass to be live, in order: no steps, a lesson problem (a deck
    that is converting or failed included), the class already live. Returns the steps. Shared
    by `start` and `reopen`."""
    steps = lessons.steps(lesson_id)
    if not steps:
        raise Blocked("Add a step first")
    problems = lessons.problems(lesson_id)
    if problems:
        raise Blocked(problems[0])
    if conn.execute(
        "SELECT 1 FROM runs WHERE class_id = ? AND status = 'live'", (class_id,)
    ).fetchone():
        raise Blocked(f"{class_name} already has a live lesson")
    return steps


def start(teacher_id: int, lesson_id: int, class_id: int) -> int:
    """Begin a run. LookupError when the lesson or the class is not the teacher's."""
    lessons.get_owned(teacher_id, lesson_id)
    cls = classes.get_owned(teacher_id, class_id)
    with db.transaction() as conn:
        steps = _gate(conn, lesson_id, class_id, cls["name"])
        already = Blocked(f"{cls['name']} already has a live lesson")
        rng = _slide_range(steps[0])
        try:
            cur = conn.execute(
                "INSERT INTO runs (lesson_id, class_id, status, current_step, current_slide,"
                " started_at) VALUES (?, ?, 'live', 0, ?, ?)",
                (lesson_id, class_id, rng[0] if rng else 0, db.now()),
            )
        except sqlite3.IntegrityError:
            raise already from None
        return int(cur.lastrowid)  # type: ignore[arg-type]


def get_owned(
    teacher_id: int, run_id: int, conn: sqlite3.Connection | None = None
) -> sqlite3.Row:
    """The run row, or LookupError when it is missing or its lesson or class is not the
    teacher's."""
    with db.reading(conn) as c:
        row = c.execute(
            "SELECT r.* FROM runs r JOIN lessons l ON l.id = r.lesson_id"
            " JOIN classes c ON c.id = r.class_id"
            " WHERE r.id = ? AND l.teacher_id = ? AND c.teacher_id = ?",
            (run_id, teacher_id, teacher_id),
        ).fetchone()
    if row is None:
        raise LookupError(f"run {run_id} not found")
    return row


def list_for(teacher_id: int, *, live_only: bool = False) -> list[dict[str, Any]]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT r.id, r.lesson_id, l.title AS lesson_title, r.class_id, c.name AS class_name,"
            " r.started_at FROM runs r JOIN lessons l ON l.id = r.lesson_id"
            " JOIN classes c ON c.id = r.class_id"
            " WHERE l.teacher_id = ? AND c.teacher_id = ?"
            + (" AND r.status = 'live'" if live_only else "")
            + " ORDER BY r.started_at DESC, r.id DESC",
            (teacher_id, teacher_id),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def live_for_class(class_id: int, conn: sqlite3.Connection | None = None) -> sqlite3.Row | None:
    with db.reading(conn) as c:
        return c.execute(
            "SELECT * FROM runs WHERE class_id = ? AND status = 'live'", (class_id,)
        ).fetchone()


def past_grace(stamp: str | None, now: str) -> bool:
    """True when `stamp` lies more than `GRACE_S` before `now` (exactly `GRACE_S` is still
    inside), or is missing. Stamps are parsed, never compared as text: the real clock writes
    milliseconds and a pinned one may not."""
    if stamp is None:
        return True
    return datetime.fromisoformat(now) - datetime.fromisoformat(stamp) > timedelta(
        seconds=GRACE_S
    )


def writable_for_class(class_id: int) -> sqlite3.Row | None:
    """The run a student of the class may still write to: the live run, else the run that
    ended last if it ended within `GRACE_S`, else None."""
    conn = db.connect()
    try:
        live = conn.execute(
            "SELECT * FROM runs WHERE class_id = ? AND status = 'live'", (class_id,)
        ).fetchone()
        if live is not None:
            return live
        ended = conn.execute(
            "SELECT id, ended_at FROM runs WHERE class_id = ? AND status = 'ended'"
            " AND ended_at IS NOT NULL",
            (class_id,),
        ).fetchall()
        if not ended:
            return None
        last = max(ended, key=lambda r: (datetime.fromisoformat(r["ended_at"]), r["id"]))
        if past_grace(last["ended_at"], db.now()):
            return None
        return conn.execute("SELECT * FROM runs WHERE id = ?", (last["id"],)).fetchone()
    finally:
        conn.close()


def end(run_id: int) -> None:
    """End the run and clear its timer. Ending an ended run does nothing."""
    with db.transaction() as conn:
        row = conn.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise LookupError(f"run {run_id} does not exist")
        if row["status"] == "ended":
            return
        bump(conn, run_id)
        conn.execute(
            "UPDATE runs SET status = 'ended', ended_at = ?, timer_ends_at = NULL,"
            " timer_label = NULL WHERE id = ?",
            (db.now(), run_id),
        )


def reopen(run_id: int) -> None:
    """Make an ended run live again, where it was, under the same refusals as `start` (the
    lesson may have been edited since). A position the edited lesson no longer has is re-seated
    on its last step and slide, and a stretch that no longer fits is cleared. Reopening a live
    run does nothing."""
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT r.*, c.name AS class_name FROM runs r JOIN classes c ON c.id = r.class_id"
            " WHERE r.id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise LookupError(f"run {run_id} does not exist")
        if row["status"] == "live":
            return
        steps = _gate(conn, row["lesson_id"], row["class_id"], row["class_name"])
        step = min(row["current_step"], len(steps) - 1)
        slide = row["current_slide"]
        rng = _slide_range(steps[step])
        if rng is not None:
            slide = min(max(slide, rng[0]), rng[1])
        first, last = row["stretch_first"], row["stretch_last"]
        if first is not None and not (0 <= first <= last < len(steps)):
            first = last = None
        bump(conn, run_id)
        conn.execute(
            "UPDATE runs SET status = 'live', ended_at = NULL, current_step = ?,"
            " current_slide = ?, stretch_first = ?, stretch_last = ? WHERE id = ?",
            (step, slide, first, last, run_id),
        )


def _set_position(conn: sqlite3.Connection, run_id: int, step: int, slide: int | None) -> None:
    bump(conn, run_id)
    if slide is None:
        conn.execute("UPDATE runs SET current_step = ? WHERE id = ?", (step, run_id))
    else:
        conn.execute(
            "UPDATE runs SET current_step = ?, current_slide = ? WHERE id = ?",
            (step, slide, run_id),
        )


def move(
    run_id: int, direction: Literal["next", "back"], expected: tuple[int, int]
) -> None:
    """Next or Back by one slide inside a slides step, else by one step. `expected` is
    `(current_step, current_slide)` as the console showed it: a double press, or a move made
    from another device, finds the lesson elsewhere and is refused."""
    with db.transaction() as conn:
        run = live_row(conn, run_id)
        here = (run["current_step"], run["current_slide"])
        if here != tuple(expected):
            raise Blocked(MOVED_ON)
        steps = lessons.steps(run["lesson_id"])
        step, slide = here
        if not 0 <= step < len(steps):
            raise Blocked(MOVED_ON)  # the lesson was edited under it; never index outside
        rng = _slide_range(steps[step]) if step < len(steps) else None
        if direction == "next":
            if rng and slide < rng[1]:
                _set_position(conn, run_id, step, slide + 1)
            elif step + 1 < len(steps):
                nxt = _slide_range(steps[step + 1])
                _set_position(conn, run_id, step + 1, nxt[0] if nxt else None)
            else:
                raise Blocked("This is the last step")
        else:
            if rng and slide > rng[0]:
                _set_position(conn, run_id, step, slide - 1)
            elif step > 0:
                prev = _slide_range(steps[step - 1])
                _set_position(conn, run_id, step - 1, prev[1] if prev else None)
            else:
                raise Blocked("This is the first step")


def go_to(run_id: int, step: int, slide: int | None = None) -> None:
    """Jump to a step (and a 0-based deck index, defaulting to a slides step's first slide).
    ValueError for a step that does not exist or a slide outside a slides step's range."""
    with db.transaction() as conn:
        run = live_row(conn, run_id)
        steps = lessons.steps(run["lesson_id"])
        if not 0 <= step < len(steps):
            raise ValueError(f"step must be 0 to {len(steps) - 1}")
        rng = _slide_range(steps[step])
        if rng is None:
            _set_position(conn, run_id, step, None)
            return
        if slide is None:
            slide = rng[0]
        elif not rng[0] <= slide <= rng[1]:
            raise ValueError(f"slide must be {rng[0]} to {rng[1]} for that step")
        _set_position(conn, run_id, step, slide)


def open_stretch(run_id: int, first: int, last: int) -> None:
    """Let students work through steps `first..last` at their own pace."""
    with db.transaction() as conn:
        run = live_row(conn, run_id)
        count = len(lessons.steps(run["lesson_id"]))
        if not 0 <= first <= last < count:
            raise ValueError(f"a stretch is steps 0 to {count - 1}, with the first not after the last")
        bump(conn, run_id)
        conn.execute(
            "UPDATE runs SET stretch_first = ?, stretch_last = ? WHERE id = ?",
            (first, last, run_id),
        )


def close_stretch(run_id: int, to: int | None = None) -> None:
    """Bring the class back together at step `to` (default: the step after the stretch,
    clamped to the last step). Students' own positions are kept."""
    with db.transaction() as conn:
        run = live_row(conn, run_id)
        if run["stretch_first"] is None:
            raise Blocked("No stretch is open")
        steps = lessons.steps(run["lesson_id"])
        if not steps:
            raise Blocked("Add a step first")
        last_step = len(steps) - 1
        target = run["stretch_last"] + 1 if to is None else to
        if target < 0:
            raise ValueError("step must not be negative")
        target = min(target, last_step)
        rng = _slide_range(steps[target])
        _set_position(conn, run_id, target, rng[0] if rng else None)
        conn.execute(
            "UPDATE runs SET stretch_first = NULL, stretch_last = NULL WHERE id = ?", (run_id,)
        )


Access = Literal["open", "review", "locked"]


def access(run: Mapping[str, Any], position: int) -> Access:
    """What a student may do at step `position`: `open` (work on it), `review` (look back),
    `locked` (not yet). An ended run is all review."""
    if run["status"] != "live":
        return "review"
    first = run["stretch_first"]
    if first is not None:
        if position < first:
            return "review"
        return "open" if position <= run["stretch_last"] else "locked"
    cur = run["current_step"]
    if position < cur:
        return "review"
    return "open" if position == cur else "locked"


def view_position(
    run: Mapping[str, Any], position: int | None, bounds: tuple[int, int] | None
) -> int:
    """The step a student sees: the teacher's step when following; inside a stretch their own
    saved `position` (`last + 1` means done), but only when it was saved under this same stretch
    (`bounds == (first, last)`) and lies in `first..last + 1`; otherwise the stretch's first."""
    first = run["stretch_first"]
    if first is None:
        return int(run["current_step"])
    last = run["stretch_last"]
    if position is not None and bounds == (first, last) and first <= position <= last + 1:
        return position
    return int(first)
