"""A student's place in a run: presence, their own position inside a stretch, and the steps
they have opened.

Presence rides the student's 1 Hz poll but never bumps a revision: `touch` rewrites
`last_seen_at` at most every `HEARTBEAT_MIN_INTERVAL_S` and reads first on a plain connection,
so an unchanged poll inside that window costs no write at all. Only `move_self` and `opened`
bump the member's `rev`, which is what the student's `me` payload is keyed by."""

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from app import db
from app.core.errors import Blocked
from app.services import runs

ONLINE_WINDOW_S = 30
# Must stay well under ONLINE_WINDOW_S.
HEARTBEAT_MIN_INTERVAL_S = 5
LEADING = "Your teacher is leading right now"
NOT_OPEN = "That step isn't open yet"
NOT_IN_STRETCH = "That step isn't part of the open stretch"


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def join(conn: sqlite3.Connection, run_id: int, student_id: int) -> None:
    """Give the student their row in the run on the caller's write transaction, if they have
    none yet. Never bumps a revision."""
    now = db.now()
    conn.execute(
        "INSERT OR IGNORE INTO run_members (run_id, student_id, joined_at, last_seen_at)"
        " VALUES (?, ?, ?, ?)",
        (run_id, student_id, now, now),
    )


def touch(run_id: int, student_id: int, conn: sqlite3.Connection | None = None) -> None:
    """Record that the student is here now: insert their row on first sight, else rewrite
    `last_seen_at` when it is `HEARTBEAT_MIN_INTERVAL_S` old or more. Never bumps a revision."""
    with db.reading(conn) as c:
        row = c.execute(
            "SELECT last_seen_at FROM run_members WHERE run_id = ? AND student_id = ?",
            (run_id, student_id),
        ).fetchone()
    if row is not None:
        age = _parse(db.now()) - _parse(row["last_seen_at"])
        if age < timedelta(seconds=HEARTBEAT_MIN_INTERVAL_S):
            return
    with db.transaction() as conn:
        join(conn, run_id, student_id)
        conn.execute(
            "UPDATE run_members SET last_seen_at = ? WHERE run_id = ? AND student_id = ?",
            (db.now(), run_id, student_id),
        )


def move_self(run_id: int, student_id: int, position: int) -> None:
    """Move the student to step `position` of the open stretch (`last + 1` is done).
    Blocked when no stretch is open, ValueError outside `first..last + 1`."""
    with db.transaction() as conn:
        run = runs.live_row(conn, run_id)
        if run["stretch_first"] is None:
            raise Blocked(LEADING)
        if not run["stretch_first"] <= position <= run["stretch_last"] + 1:
            raise ValueError(NOT_IN_STRETCH)
        join(conn, run_id, student_id)
        now = db.now()
        conn.execute(
            "UPDATE run_members SET position = ?, position_first = ?, position_last = ?,"
            " rev = rev + 1, last_activity_at = ?, last_seen_at = ?"
            " WHERE run_id = ? AND student_id = ?",
            (position, run["stretch_first"], run["stretch_last"], now, now, run_id, student_id),
        )


def step_access(conn: sqlite3.Connection, run: sqlite3.Row, step_id: int) -> tuple[int, runs.Access]:
    """The step's position in the run's lesson and what a student may do there. LookupError
    when the step is not in the lesson."""
    row = conn.execute(
        "SELECT position FROM steps WHERE id = ? AND lesson_id = ?", (step_id, run["lesson_id"])
    ).fetchone()
    if row is None:
        raise LookupError(f"step {step_id} is not in this lesson")
    return row["position"], runs.access(run, row["position"])


def opened(run_id: int, student_id: int, step_id: int) -> None:
    """Note that the student opened a step. LookupError when the step is not in the run's
    lesson, Blocked when it is locked for them. Opening the same step again does nothing."""
    with db.transaction() as conn:
        run = runs.live_row(conn, run_id)
        if step_access(conn, run, step_id)[1] == "locked":
            raise Blocked(NOT_OPEN)
        join(conn, run_id, student_id)
        row = conn.execute(
            "SELECT opened_json FROM run_members WHERE run_id = ? AND student_id = ?",
            (run_id, student_id),
        ).fetchone()
        ids = set(json.loads(row["opened_json"]))
        if step_id in ids:
            return
        ids.add(step_id)
        now = db.now()
        conn.execute(
            "UPDATE run_members SET opened_json = ?, rev = rev + 1, last_activity_at = ?,"
            " last_seen_at = ? WHERE run_id = ? AND student_id = ?",
            (json.dumps(sorted(ids)), now, now, run_id, student_id),
        )


def snapshot(
    run_id: int, student_id: int, conn: sqlite3.Connection | None = None
) -> dict[str, Any]:
    """`{rev, position, bounds, opened}`; `bounds` is the `[first, last]` of the stretch the
    position was saved under. A student with no row yet is `{0, None, None, []}`."""
    with db.reading(conn) as c:
        row = c.execute(
            "SELECT rev, position, position_first, position_last, opened_json FROM run_members"
            " WHERE run_id = ? AND student_id = ?",
            (run_id, student_id),
        ).fetchone()
    if row is None:
        return {"rev": 0, "position": None, "bounds": None, "opened": []}
    bounds = None if row["position_first"] is None else [row["position_first"], row["position_last"]]
    return {
        "rev": row["rev"], "position": row["position"], "bounds": bounds,
        "opened": json.loads(row["opened_json"]),
    }
