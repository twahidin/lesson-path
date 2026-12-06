"""The teacher's live dashboard: every rostered student, where they are, and a per-step summary.

Read-only. One query per table (run, roster, members, steps) however many students there are.
Online status depends on the clock, not on a revision, so the route answers this every poll."""

import json
from datetime import datetime, timedelta
from typing import Any

from app import db
from app.modules import REGISTRY
from app.services import runs
from app.services.members import ONLINE_WINDOW_S

STUCK_AFTER_S = 300


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def live(run_id: int) -> dict[str, Any]:
    """`{students, steps, online, of}`. LookupError when the run does not exist."""
    conn = db.connect()
    try:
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
    finally:
        conn.close()

    now = _parse(db.now())
    live_now = run["status"] == "live"
    by_position = {s["position"]: REGISTRY.get(s["type"]) for s in step_rows}
    out: list[dict[str, Any]] = []
    for st in sorted(roster, key=lambda r: (r["name"].casefold(), r["id"])):
        m = members.get(st["id"])
        if m is None:
            out.append({
                "id": st["id"], "name": st["name"], "online": False, "view_step": None,
                "done": False, "stuck": False,
                "steps": {str(s["id"]): "not_started" for s in step_rows},
            })
            continue
        online = live_now and now - _parse(m["last_seen_at"]) <= timedelta(seconds=ONLINE_WINDOW_S)
        bounds = None if m["position_first"] is None else (m["position_first"], m["position_last"])
        view = runs.view_position(run, m["position"], bounds)
        done = run["stretch_first"] is not None and view == run["stretch_last"] + 1
        module = None if done else by_position.get(view)
        idle_since = _parse(m["last_activity_at"] or m["joined_at"])
        stuck = (
            online
            and module is not None
            and module.tracks_activity
            and now - idle_since > timedelta(seconds=STUCK_AFTER_S)
        )
        opened = set(json.loads(m["opened_json"]))
        out.append({
            "id": st["id"], "name": st["name"], "online": online, "view_step": view,
            "done": done, "stuck": stuck,
            "steps": {str(s["id"]): "opened" if s["id"] in opened else "not_started"
                      for s in step_rows},
        })

    steps = []
    for s in step_rows:
        module = REGISTRY.get(s["type"])
        statuses = [x["steps"][str(s["id"])] for x in out]
        steps.append({
            "id": s["id"], "position": s["position"], "type": s["type"], "title": s["title"],
            "summary": module.summary(statuses, len(out)) if module else {},
        })
    return {
        "students": out,
        "steps": steps,
        "online": sum(1 for x in out if x["online"]),
        "of": len(out),
    }
