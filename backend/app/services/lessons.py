"""Lessons and their ordered steps. A step's type is looked up in `app.modules`; nothing here
knows what a slides step is."""

import json
import sqlite3
from typing import Any

from app import db
from app import modules
from app.core.errors import Blocked
from app.modules import LessonContext

MAX_TITLE = 80


class StepInvalid(ValueError):
    """Step `index` (0-based, its place in the request) cannot be saved."""

    def __init__(self, index: int, message: str) -> None:
        super().__init__(message)
        self.index = index
        self.message = message


def _title(raw: str, *, allow_empty: bool) -> str:
    title = raw.strip()
    if (not title and not allow_empty) or len(title) > MAX_TITLE:
        low = "0" if allow_empty else "1"
        raise ValueError(f"a title is {low} to {MAX_TITLE} characters")
    return title


def create(teacher_id: int, title: str) -> int:
    title = _title(title, allow_empty=False)
    now = db.now()
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO lessons (teacher_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (teacher_id, title, now, now),
        )
        return int(cur.lastrowid)  # type: ignore[arg-type]


def list_for(teacher_id: int) -> list[dict[str, Any]]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT l.id, l.title, l.updated_at,"
            " (SELECT COUNT(*) FROM steps s WHERE s.lesson_id = l.id) AS step_count,"
            " d.status AS deck_status"
            " FROM lessons l LEFT JOIN decks d ON d.lesson_id = l.id"
            " WHERE l.teacher_id = ? ORDER BY l.updated_at DESC, l.id DESC",
            (teacher_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def get_owned(teacher_id: int, lesson_id: int) -> sqlite3.Row:
    """The lesson row, or LookupError when it is missing or another teacher's."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM lessons WHERE id = ? AND teacher_id = ?", (lesson_id, teacher_id)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise LookupError(f"lesson {lesson_id} not found")
    return row


def rename(teacher_id: int, lesson_id: int, title: str) -> None:
    title = _title(title, allow_empty=False)
    with db.transaction() as conn:
        cur = conn.execute(
            "UPDATE lessons SET title = ?, updated_at = ? WHERE id = ? AND teacher_id = ?",
            (title, db.now(), lesson_id, teacher_id),
        )
        if cur.rowcount == 0:
            raise LookupError(f"lesson {lesson_id} not found")


def delete(teacher_id: int, lesson_id: int) -> None:
    """Removes the lesson with its deck, slides and steps. Stored files stay: they are
    content-addressed and may be shared; sweeping orphans is a later job."""
    with db.transaction() as conn:
        cur = conn.execute(
            "DELETE FROM lessons WHERE id = ? AND teacher_id = ?", (lesson_id, teacher_id)
        )
        if cur.rowcount == 0:
            raise LookupError(f"lesson {lesson_id} not found")


def _rows_to_steps(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [
        {
            "id": r["id"],
            "position": r["position"],
            "type": r["type"],
            "title": r["title"],
            "settings": json.loads(r["settings_json"]),
        }
        for r in rows
    ]


def steps(lesson_id: int) -> list[dict[str, Any]]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, position, type, title, settings_json FROM steps"
            " WHERE lesson_id = ? ORDER BY position",
            (lesson_id,),
        ).fetchall()
    finally:
        conn.close()
    return _rows_to_steps(rows)


def _context(conn: sqlite3.Connection, lesson_id: int) -> LessonContext:
    row = conn.execute(
        "SELECT status, slide_count FROM decks WHERE lesson_id = ?", (lesson_id,)
    ).fetchone()
    ready = row is not None and row["status"] == "ready"
    return LessonContext(slide_count=int(row["slide_count"]) if ready else None)


def replace_steps(
    teacher_id: int, lesson_id: int, items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Make the lesson's steps exactly `items`, in order. Every item is validated before
    anything is written (`StepInvalid` names the first bad one). An item with an `id` keeps that
    step's row; one without is new; a step not mentioned is removed."""
    get_owned(teacher_id, lesson_id)
    with db.transaction() as conn:
        if conn.execute(
            "SELECT 1 FROM runs WHERE lesson_id = ? AND status = 'live'", (lesson_id,)
        ).fetchone():
            raise Blocked("End the live lesson before changing its steps")
        ctx = _context(conn, lesson_id)
        existing = {
            r["id"]
            for r in conn.execute("SELECT id FROM steps WHERE lesson_id = ?", (lesson_id,))
        }
        clean: list[tuple[int | None, str, str, str]] = []
        seen: set[int] = set()
        for i, item in enumerate(items):
            try:
                if not isinstance(item, dict):
                    raise ValueError("That step isn't in the right shape")
                sid = item.get("id")
                if sid is not None:
                    if isinstance(sid, bool) or not isinstance(sid, int) or sid not in existing:
                        raise ValueError("That step isn't part of this lesson")
                    if sid in seen:
                        raise ValueError("That step appears twice")
                    seen.add(sid)
                kind = item.get("type")
                module = modules.get(kind if isinstance(kind, str) else "")
                raw_title = item.get("title")
                if raw_title is None:
                    raw_title = ""
                if not isinstance(raw_title, str):
                    raise ValueError("A step's title must be text")
                title = _title(raw_title, allow_empty=True)
                settings = module.validate(item.get("settings", {}), ctx)
            except ValueError as e:
                raise StepInvalid(i, str(e)) from None
            clean.append((sid, module.type, title, json.dumps(settings)))
        # Park kept rows on negative positions so reordering never trips UNIQUE(lesson_id, position).
        conn.execute("UPDATE steps SET position = -id WHERE lesson_id = ?", (lesson_id,))
        for gone in existing - seen:
            conn.execute("DELETE FROM steps WHERE id = ?", (gone,))
        now = db.now()
        for pos, (sid, typ, title, settings_json) in enumerate(clean):
            if sid is None:
                conn.execute(
                    "INSERT INTO steps (lesson_id, position, type, title, settings_json,"
                    " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (lesson_id, pos, typ, title, settings_json, now),
                )
            else:
                conn.execute(
                    "UPDATE steps SET position = ?, type = ?, title = ?, settings_json = ?"
                    " WHERE id = ?",
                    (pos, typ, title, settings_json, sid),
                )
        conn.execute("UPDATE lessons SET updated_at = ? WHERE id = ?", (now, lesson_id))
    return steps(lesson_id)


def problems(lesson_id: int) -> list[str]:
    """Sentences for steps whose saved settings no longer fit the lesson, in step order."""
    conn = db.connect()
    try:
        ctx = _context(conn, lesson_id)
        rows = conn.execute(
            "SELECT id, position, type, title, settings_json FROM steps"
            " WHERE lesson_id = ? ORDER BY position",
            (lesson_id,),
        ).fetchall()
    finally:
        conn.close()
    out = []
    for number, step in enumerate(_rows_to_steps(rows), start=1):
        found = modules.get(step["type"]).problem(step["settings"], ctx, number)
        if found:
            out.append(found)
    return out
