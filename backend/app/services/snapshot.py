"""A run's snapshot, cached by revision.

Every student device polls once a second, so an unchanged poll must cost one indexed read of
the revision and nothing else. The snapshot is rebuilt once per revision however many devices
poll. Writers bump `runs.rev` in their own transaction, so the cache never needs invalidating
on a write.

The dict returned is shared between callers: read it, never mutate it. It holds no speaker
notes: those are teacher-only (`GET /api/teacher/runs/{id}/notes`). It never holds a blank's
answers either, released or not: only the handout's version, and whether the answers are out.
While a run of its lesson is live, a handout changes only when the teacher fixes a blank's key
after a release (`handouts.edit_blank`), and that bumps every live run's revision with the
version, so the version is safe to cache by the run's revision.
"""

import sqlite3
from typing import Any

from app import db
from app.services import decks, lessons

# run id -> (rev, started_at, snapshot). `started_at` guards against an id that was deleted and
# reused: a different run at the same rev must never hit.
_cache: dict[int, tuple[int, str, dict[str, Any]]] = {}


def clear_cache() -> None:
    _cache.clear()


def _build(conn: sqlite3.Connection, run_id: int) -> dict[str, Any]:
    r = conn.execute(
        "SELECT r.*, l.title FROM runs r JOIN lessons l ON l.id = r.lesson_id WHERE r.id = ?",
        (run_id,),
    ).fetchone()
    deck = decks.view(r["lesson_id"])
    handout = conn.execute(
        "SELECT version FROM handouts WHERE lesson_id = ?", (r["lesson_id"],)
    ).fetchone()
    return {
        "id": r["id"],
        "rev": r["rev"],
        "started_at": r["started_at"],
        "status": r["status"],
        "title": r["title"],
        "current_step": r["current_step"],
        "current_slide": r["current_slide"],
        "stretch": (
            None
            if r["stretch_first"] is None
            else {"first": r["stretch_first"], "last": r["stretch_last"]}
        ),
        "timer": (
            None
            if r["timer_ends_at"] is None
            else {"ends_at": r["timer_ends_at"], "label": r["timer_label"]}
        ),
        "steps": lessons.steps(r["lesson_id"]),
        "slides": [{"image": s["image"], "thumb": s["thumb"]} for s in deck["slides"]]
        if deck
        else [],
        "handout": None if handout is None else {"version": handout["version"]},
        "answers_released": r["answers_released_at"] is not None,
    }


def run(run_id: int, conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """The run's snapshot. LookupError when it does not exist. Reads on `conn` when given."""
    with db.reading(conn) as c:
        row = c.execute("SELECT rev, started_at FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            _cache.pop(run_id, None)
            raise LookupError(f"run {run_id} does not exist")
        hit = _cache.get(run_id)
        if hit is not None and hit[0] == row["rev"] and hit[1] == row["started_at"]:
            return hit[2]
        built = _build(c, run_id)
        # keyed by the revision the build itself read, which a concurrent write may have moved on
        _cache[run_id] = (built["rev"], built.pop("started_at"), built)
        return built
