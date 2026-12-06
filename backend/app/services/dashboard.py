"""The teacher's live dashboard: every rostered student, where they are, and a per-step summary.

Read-only. One query per table (run, roster, members, steps, step states) however many students
there are. Online status depends on the clock, not on a revision, so the route answers this
every poll."""

import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from app import db
from app.modules import REGISTRY, Cell
from app.services import answers, lessons, runs
from app.services.members import ONLINE_WINDOW_S

STUCK_AFTER_S = 300


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def cell(state: sqlite3.Row | None, opened: bool) -> Cell:
    """A student's cell for one step: `done` when completed; `in_progress` with progress above
    0, a score, saved state or a kept event; `opened` when opened (or on screen for a while);
    else `not_started`. (Public: an interactive's detail builds the same cells for its summary.)"""
    if state is None:
        return {"status": "opened" if opened else "not_started", "progress": None,
                "score": None, "max": None, "seconds": 0}
    if state["completed_at"] is not None:
        status = "done"
    elif (
        (state["progress"] or 0) > 0
        or state["score"] is not None
        or state["saved"]
        or state["events"] > 0
    ):
        status = "in_progress"
    elif opened or state["seconds"] > 0:
        status = "opened"
    else:
        status = "not_started"
    return {"status": status, "progress": state["progress"], "score": state["score"],
            "max": state["max_score"], "seconds": state["seconds"]}


def live(run_id: int, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """`{students, steps, online, of, notes}`. LookupError when the run does not exist."""
    with db.reading(conn) as conn:
        run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if run is None:
            raise LookupError(f"run {run_id} does not exist")
        roster = conn.execute(
            "SELECT id, name FROM students WHERE class_id = ?", (run["class_id"],)
        ).fetchall()
        members = {
            m["student_id"]: m
            for m in conn.execute("SELECT * FROM run_members WHERE run_id = ?", (run_id,))
        }
        step_rows = conn.execute(
            "SELECT id, position, type, title FROM steps WHERE lesson_id = ? ORDER BY position",
            (run["lesson_id"],),
        ).fetchall()
        blank_rows = conn.execute(
            "SELECT b.id, b.answers_json, b.match_case FROM blanks b"
            " JOIN handouts h ON h.id = b.handout_id WHERE h.lesson_id = ?",
            (run["lesson_id"],),
        ).fetchall()
        # never the saved state itself: it can be 64 KB per student per step, every poll.
        # `called`: the page reported something besides time on screen (work, or events that
        # were all dropped), so its silence can mean the student is stuck.
        state_rows = conn.execute(
            "SELECT student_id, step_id, progress, score, max_score, completed_at, events,"
            " seconds, state_json IS NOT NULL AS saved,"
            f" ({lessons.STATE_WORK} OR dropped_events > 0) AS called"
            " FROM step_states WHERE run_id = ?",
            (run_id,),
        ).fetchall()
        filled_rows = (
            conn.execute(
                "SELECT student_id, blank_id, value FROM blank_answers"
                " WHERE run_id = ? AND value <> ''",
                (run_id,),
            ).fetchall()
            if blank_rows
            else []
        )

    has_handout = bool(blank_rows)
    blanks = {
        b["id"]: (json.loads(b["answers_json"]), bool(b["match_case"])) for b in blank_rows
    }
    counts: dict[int, list[int]] = {}  # student id -> [filled, correct]
    for a in filled_rows:
        if a["blank_id"] not in blanks:
            continue
        accepted, match_case = blanks[a["blank_id"]]
        c = counts.setdefault(a["student_id"], [0, 0])
        c[0] += 1
        c[1] += answers.is_correct(a["value"], accepted, match_case)

    states = {(r["student_id"], r["step_id"]): r for r in state_rows}

    def cells(student_id: int, opened: set[int]) -> dict[str, Cell]:
        return {
            str(s["id"]): cell(states.get((student_id, s["id"])), s["id"] in opened)
            for s in step_rows
        }

    now = _parse(db.now())
    live_now = run["status"] == "live"
    by_position = {s["position"]: (s["id"], REGISTRY.get(s["type"])) for s in step_rows}
    out: list[dict[str, Any]] = []
    for st in sorted(roster, key=lambda r: (r["name"].casefold(), r["id"])):
        m = members.get(st["id"])
        if m is None:
            out.append({
                "id": st["id"], "name": st["name"], "online": False, "view_step": None,
                "done": False, "stuck": False, "notes": None,
                "steps": cells(st["id"], set()),
            })
            continue
        online = live_now and now - _parse(m["last_seen_at"]) <= timedelta(seconds=ONLINE_WINDOW_S)
        bounds = None if m["position_first"] is None else (m["position_first"], m["position_last"])
        view = runs.view_position(run, m["position"], bounds)
        done = run["stretch_first"] is not None and view == run["stretch_last"] + 1
        step_id, module = (None, None) if done else by_position.get(view, (None, None))
        idle_since = _parse(m["last_activity_at"] or m["joined_at"])
        state = states.get((st["id"], step_id))
        stuck = (
            online
            and module is not None
            and module.tracks_activity
            and (not module.stuck_needs_report or (state is not None and bool(state["called"])))
            and now - idle_since > timedelta(seconds=STUCK_AFTER_S)
        )
        opened = set(json.loads(m["opened_json"]))
        out.append({
            "id": st["id"], "name": st["name"], "online": online, "view_step": view,
            "done": done, "stuck": stuck, "notes": None,
            "steps": cells(st["id"], opened),
        })

    steps = []
    for s in step_rows:
        module = REGISTRY.get(s["type"])
        column = [x["steps"][str(s["id"])] for x in out]
        steps.append({
            "id": s["id"], "position": s["position"], "type": s["type"], "title": s["title"],
            "summary": module.summary(column, len(out)) if module else {},
        })
    notes = None
    if has_handout:
        total_filled = total_right = 0
        for x in out:
            filled, right = counts.get(x["id"], (0, 0))
            x["notes"] = {"filled": filled, "correct": right}
            total_filled += filled
            total_right += right
        notes = {
            "blanks": len(blanks),
            "filled_pct": answers.percent(total_filled, len(blanks) * len(out)),
            "right_pct": answers.percent(total_right, total_filled),
        }
    return {
        "notes": notes,
        "students": out,
        "steps": steps,
        "online": sum(1 for x in out if x["online"]),
        "of": len(out),
    }
