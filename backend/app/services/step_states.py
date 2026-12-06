"""An interactive step's per-student state: what the page reports (progress, score, completion,
events, time on screen) and the state it saves for the student to come back to.

The page is untrusted, so everything is checked again here: a bad event is dropped and counted,
never stored, and at most `EVENTS_PER_SECOND` events per student are kept in any rolling second
(an in-process limiter, which one uvicorn worker makes whole). Nothing here bumps a revision.

Late writes: a write is accepted for a step that is `open` or `review` (the class moved on, or
was brought back) and refused for one that is `locked`; a run that has ended takes writes for
`runs.GRACE_S` more. The caller finds the run with `runs.writable_for_class`."""

import json
import math
import sqlite3
import threading
import time
from collections import deque
from typing import Any

import orjson

from app import db
from app.core.errors import Blocked
from app.modules.interactive import InteractiveModule
from app.services import dashboard, members, runs

NOT_OPEN = "That step isn't open right now"
NOT_IN_LESSON = "That step isn't in this lesson"
NOT_INTERACTIVE = "That step doesn't take reports"
STATE_TOO_BIG = "Saved state is over 64 KB"

MAX_EVENT_NAME = 64
MAX_EVENT_BYTES = 2048
MAX_STATE_BYTES = 64 * 1024
MAX_SECONDS = 120
EVENTS_PER_SECOND = 10

# The limiter's clock: monotonic, so a wall-clock change never opens or shuts the window.
# Replaceable in tests.
_clock = time.monotonic
# (run id, student id) -> the `_clock()` times of the events kept in the last second
_recent: dict[tuple[int, int], deque[float]] = {}
_recent_lock = threading.Lock()


def clear_limits() -> None:
    """Forget every student's recent events (tests: a fresh database reuses ids)."""
    with _recent_lock:
        _recent.clear()


def _admit(key: tuple[int, int], wanted: int) -> int:
    """How many of `wanted` events the student may keep now, recording them as kept."""
    now = _clock()
    with _recent_lock:
        times = _recent.setdefault(key, deque())
        while times and now - times[0] >= 1.0:
            times.popleft()
        take = min(wanted, EVENTS_PER_SECOND - len(times))
        times.extend([now] * take)
        if not times:
            del _recent[key]
        return take


def _json(value: Any) -> str:
    """`value` as compact JSON, as the browser's `JSON.stringify` writes it. ValueError when it
    is not JSON, cannot be stored as UTF-8 (a lone surrogate), or could not be sent back: the
    API answers through orjson (`main.ORJSONResponse`), which refuses an integer outside 64 bits
    and nesting deeper than 255, so a state it cannot write would break every later `load`."""
    try:
        text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        text.encode("utf-8")
        orjson.dumps(value)
    except (TypeError, ValueError, RecursionError):  # orjson.JSONEncodeError is a TypeError
        raise ValueError("That isn't JSON the lesson can keep") from None
    return text


def _event(name: Any, data: Any) -> tuple[str, str] | None:
    """`(name, data_json)` when the event is within the limits, else None."""
    if not isinstance(name, str) or not 1 <= len(name) <= MAX_EVENT_NAME:
        return None
    try:
        name.encode("utf-8")
        data_json = _json(data)
    except ValueError:  # UnicodeEncodeError is one
        return None
    if len(data_json.encode("utf-8")) > MAX_EVENT_BYTES:
        return None
    return name, data_json


def _finite(v: Any) -> bool:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:  # an int too large for a float
        return False


def _check_figures(
    progress: float | None, score: tuple[float, float] | None, dropped: int, seconds: int
) -> None:
    if progress is not None and not (_finite(progress) and 0 <= progress <= 1):
        raise ValueError("Progress must be from 0 to 1")
    if score is not None:
        points, most = score
        if not (_finite(points) and _finite(most) and most > 0 and 0 <= points <= most):
            raise ValueError("A score must be from 0 to its maximum, which must be above 0")
    if isinstance(dropped, bool) or not isinstance(dropped, int) or dropped < 0:
        raise ValueError("Dropped events must be a count")
    if isinstance(seconds, bool) or not isinstance(seconds, int) or not 0 <= seconds <= MAX_SECONDS:
        raise ValueError(f"Seconds on screen must be 0 to {MAX_SECONDS} per report")


def _gate(conn: sqlite3.Connection, run_id: int, step_id: int) -> None:
    """Refuse a write the run or the step does not take: `Blocked(runs.ENDED)` past the grace
    after the run ended; `ValueError` for a step not in the run's lesson, or one that is not an
    interactive (so no other step can be made to hold work it can never shed); `Blocked(NOT_OPEN)`
    for a locked step. LookupError when the run does not exist."""
    run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if run is None:
        raise LookupError(f"run {run_id} does not exist")
    if run["status"] != "live" and runs.past_grace(run["ended_at"], db.now()):
        raise Blocked(runs.ENDED)
    try:
        _, access = members.step_access(conn, run, step_id)
    except LookupError:
        raise ValueError(NOT_IN_LESSON) from None
    kind = conn.execute("SELECT type FROM steps WHERE id = ?", (step_id,)).fetchone()["type"]
    if kind != InteractiveModule.type:
        raise ValueError(NOT_INTERACTIVE)
    if access == "locked":
        raise Blocked(NOT_OPEN)


def _activity(conn: sqlite3.Connection, run_id: int, student_id: int, now: str) -> None:
    conn.execute(
        "UPDATE run_members SET last_activity_at = ? WHERE run_id = ? AND student_id = ?",
        (now, run_id, student_id),
    )


_REPORT = (
    "INSERT INTO step_states (run_id, student_id, step_id, progress, score, max_score,"
    " completed_at, events, dropped_events, seconds, updated_at)"
    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    " ON CONFLICT (run_id, student_id, step_id) DO UPDATE SET"
    " progress = coalesce(excluded.progress, step_states.progress),"
    " score = coalesce(excluded.score, step_states.score),"
    " max_score = coalesce(excluded.max_score, step_states.max_score),"
    " completed_at = coalesce(step_states.completed_at, excluded.completed_at),"
    " events = step_states.events + excluded.events,"
    " dropped_events = step_states.dropped_events + excluded.dropped_events,"
    " seconds = step_states.seconds + excluded.seconds,"
    " updated_at = excluded.updated_at"
)


def report(
    run_id: int,
    student_id: int,
    step_id: int,
    *,
    progress: float | None,
    score: tuple[float, float] | None,
    completed: bool,
    events: list[tuple[str, Any]],
    dropped: int,
    seconds: int,
) -> None:
    """Record what the page reported. `progress` (0 to 1) and `score` (`(points, max)`) are
    last-wins; `completed` sets `completed_at` once and `progress` to 1. Each event is checked
    (a name of 1 to 64 characters, data of at most 2048 bytes of JSON); a bad one, and any past
    `EVENTS_PER_SECOND` in a rolling second, is dropped and counted with the client's own
    `dropped`. `seconds` (0 to 120) adds to the step's time on screen.

    Records the student's activity unless the report carries only `seconds` (time on screen is
    not activity, so it never clears "stuck"). ValueError (nothing written) for a bad figure or
    a step not in the lesson; Blocked as `_gate` says. One transaction, no revision bump."""
    _check_figures(progress, score, dropped, seconds)
    valid: list[tuple[str, str]] = []
    bad = 0
    for name, data in events:
        checked = _event(name, data)
        if checked is None:
            bad += 1
        else:
            valid.append(checked)
    active = (
        progress is not None or score is not None or completed or bool(events) or dropped > 0
    )
    with db.transaction() as conn:
        _gate(conn, run_id, step_id)
        now = db.now()
        kept = valid[: _admit((run_id, student_id), len(valid))] if valid else []
        conn.executemany(
            "INSERT INTO interactive_events (run_id, student_id, step_id, name, data_json, at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [(run_id, student_id, step_id, name, data_json, now) for name, data_json in kept],
        )
        points, most = (float(score[0]), float(score[1])) if score is not None else (None, None)
        conn.execute(
            _REPORT,
            (
                run_id, student_id, step_id,
                1.0 if completed else progress,
                points, most,
                now if completed else None,
                len(kept),
                dropped + bad + len(valid) - len(kept),
                seconds,
                now,
            ),
        )
        members.join(conn, run_id, student_id)
        if active:
            _activity(conn, run_id, student_id, now)


def save(run_id: int, student_id: int, step_id: int, state: Any) -> None:
    """Keep `state` (any JSON, at most 64 KB as UTF-8) for the student on this step, replacing
    what was saved. ValueError for state that is too big or not JSON, or a step not in the
    lesson; Blocked as `_gate` says. Records the student's activity; no revision bump."""
    text = _json(state)
    if len(text.encode("utf-8")) > MAX_STATE_BYTES:
        raise ValueError(STATE_TOO_BIG)
    with db.transaction() as conn:
        _gate(conn, run_id, step_id)
        now = db.now()
        conn.execute(
            "INSERT INTO step_states (run_id, student_id, step_id, state_json, updated_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (run_id, student_id, step_id) DO UPDATE SET"
            " state_json = excluded.state_json, updated_at = excluded.updated_at",
            (run_id, student_id, step_id, text, now),
        )
        members.join(conn, run_id, student_id)
        _activity(conn, run_id, student_id, now)


def load(run_id: int, student_id: int, step_id: int) -> Any | None:
    """What the student last saved on this step, or None before any save. Gated like a write
    (`_gate`), so a locked step gives nothing away; writes nothing."""
    conn = db.connect()
    try:
        _gate(conn, run_id, step_id)
        row = conn.execute(
            "SELECT state_json FROM step_states"
            " WHERE run_id = ? AND student_id = ? AND step_id = ?",
            (run_id, student_id, step_id),
        ).fetchone()
    finally:
        conn.close()
    if row is None or row["state_json"] is None:
        return None
    return json.loads(row["state_json"])


# --- the teacher's detail (reads only) -----------------------------------------------------------

MAX_EVENTS_SHOWN = 200


def _interactive_step(conn: sqlite3.Connection, run_id: int, step_id: int) -> sqlite3.Row:
    """The run, when `step_id` is an interactive step of its lesson. LookupError otherwise."""
    run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if run is None:
        raise LookupError(f"run {run_id} does not exist")
    step = conn.execute(
        "SELECT type FROM steps WHERE id = ? AND lesson_id = ?", (step_id, run["lesson_id"])
    ).fetchone()
    if step is None or step["type"] != InteractiveModule.type:
        raise LookupError(f"step {step_id} is not an interactive of run {run_id}")
    return run


def detail(run_id: int, step_id: int) -> dict[str, Any]:
    """The teacher's panel for an interactive in a run: one entry per student the dashboard
    lists (same order, nulls and zeros for one with no row), the class figures from the module's
    own `summary` (so they always match the dashboard), and how often each event name occurred,
    most first. LookupError for a run or step that does not exist, or a step that is not an
    interactive of the run's lesson."""
    conn = db.connect()
    try:
        run = _interactive_step(conn, run_id, step_id)
        roster = conn.execute(
            "SELECT id, name FROM students WHERE class_id = ?", (run["class_id"],)
        ).fetchall()
        states = {
            r["student_id"]: r
            for r in conn.execute(
                "SELECT student_id, progress, score, max_score, completed_at, events,"
                " dropped_events, seconds, state_json IS NOT NULL AS saved"
                " FROM step_states WHERE run_id = ? AND step_id = ?",
                (run_id, step_id),
            )
        }
        last = {
            r["student_id"]: r
            for r in conn.execute(
                "SELECT e.student_id, e.name, e.at FROM interactive_events e"
                " JOIN (SELECT student_id, max(id) AS id FROM interactive_events"
                "       WHERE run_id = ? AND step_id = ? GROUP BY student_id) m ON m.id = e.id",
                (run_id, step_id),
            )
        }
        by_name = conn.execute(
            "SELECT name, count(*) AS n FROM interactive_events WHERE run_id = ? AND step_id = ?"
            " GROUP BY name ORDER BY n DESC, name",
            (run_id, step_id),
        ).fetchall()
    finally:
        conn.close()

    listed = sorted(roster, key=lambda r: (r["name"].casefold(), r["id"]))
    out = []
    cells = []
    for st in listed:
        state = states.get(st["id"])
        cell = dashboard.cell(state, False)
        cells.append(cell)
        event = last.get(st["id"])
        out.append({
            "id": st["id"], "name": st["name"],
            "progress": cell["progress"], "score": cell["score"], "max": cell["max"],
            "completed": cell["status"] == "done", "seconds": cell["seconds"],
            "last_event": None if event is None else {"name": event["name"], "at": event["at"]},
            "dropped": 0 if state is None else state["dropped_events"],
        })
    summary = InteractiveModule().summary(cells, len(listed))
    return {
        "students": out,
        "done": summary["done"], "of": summary["of"], "mean_score_pct": summary["mean_score_pct"],
        "events_by_name": [{"name": r["name"], "count": r["n"]} for r in by_name],
    }


def student_events(run_id: int, step_id: int, student_id: int) -> list[dict[str, Any]]:
    """One student's events on the step, newest first (by id), at most 200:
    `[{name, data, at}]`, `data` parsed JSON. LookupError as `detail`, or for a student who is
    not in the run's class."""
    conn = db.connect()
    try:
        run = _interactive_step(conn, run_id, step_id)
        if conn.execute(
            "SELECT 1 FROM students WHERE id = ? AND class_id = ?", (student_id, run["class_id"])
        ).fetchone() is None:
            raise LookupError(f"student {student_id} is not in run {run_id}'s class")
        rows = conn.execute(
            "SELECT name, data_json, at FROM interactive_events"
            " WHERE run_id = ? AND step_id = ? AND student_id = ? ORDER BY id DESC LIMIT ?",
            (run_id, step_id, student_id, MAX_EVENTS_SHOWN),
        ).fetchall()
    finally:
        conn.close()
    return [{"name": r["name"], "data": json.loads(r["data_json"]), "at": r["at"]} for r in rows]
