"""Classes: a teacher's group of students, joined by a six-character code."""

import sqlite3
from typing import Any

from app import db
from app.core import codes, names
from app.services import sessions

MAX_CLASS_NAME = 60


def _clean_name(raw: str) -> str:
    name = names.clean(raw)
    if not name or len(name) > MAX_CLASS_NAME:
        raise ValueError(f"a class name is 1 to {MAX_CLASS_NAME} characters")
    return name


def create(teacher_id: int, name: str) -> int:
    name = _clean_name(name)
    with db.transaction() as conn:
        while True:
            code = codes.new_join_code()
            if conn.execute("SELECT 1 FROM classes WHERE code = ?", (code,)).fetchone() is None:
                break
        cur = conn.execute(
            "INSERT INTO classes (teacher_id, name, code, created_at) VALUES (?, ?, ?, ?)",
            (teacher_id, name, code, db.now()),
        )
        return int(cur.lastrowid)  # type: ignore[arg-type]


def list_for(teacher_id: int) -> list[dict[str, Any]]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT c.id, c.name, c.code, COUNT(s.id) AS student_count,"
            " (SELECT r.id FROM runs r WHERE r.class_id = c.id AND r.status = 'live')"
            " AS live_run_id FROM classes c"
            " LEFT JOIN students s ON s.class_id = c.id WHERE c.teacher_id = ?"
            " GROUP BY c.id ORDER BY c.name COLLATE NOCASE, c.id",
            (teacher_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def get_owned(teacher_id: int, class_id: int) -> sqlite3.Row:
    """The class row, or LookupError when it is missing or another teacher's."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM classes WHERE id = ? AND teacher_id = ?", (class_id, teacher_id)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise LookupError("class not found")
    return row


def rename(teacher_id: int, class_id: int, name: str) -> None:
    name = _clean_name(name)
    with db.transaction() as conn:
        cur = conn.execute(
            "UPDATE classes SET name = ? WHERE id = ? AND teacher_id = ?",
            (name, class_id, teacher_id),
        )
        if cur.rowcount == 0:
            raise LookupError("class not found")


def delete(teacher_id: int, class_id: int) -> None:
    with db.transaction() as conn:
        # the delete cascades to the students: revoke their tokens in the same transaction
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT s.id FROM students s JOIN classes c ON c.id = s.class_id"
                " WHERE c.id = ? AND c.teacher_id = ?",
                (class_id, teacher_id),
            )
        ]
        cur = conn.execute(
            "DELETE FROM classes WHERE id = ? AND teacher_id = ?", (class_id, teacher_id)
        )
        if cur.rowcount == 0:
            raise LookupError("class not found")
        sessions.revoke_subjects(conn, "student", ids)


def by_code(code: str) -> sqlite3.Row | None:
    """The class a typed code names (any case, stray spaces and dashes ignored), or None."""
    code = codes.normalise(code)
    if len(code) != codes.CODE_LENGTH:
        return None
    conn = db.connect()
    try:
        return conn.execute("SELECT * FROM classes WHERE code = ?", (code,)).fetchone()
    finally:
        conn.close()


def name_of(class_id: int, conn: sqlite3.Connection | None = None) -> str | None:
    """The class's name, or None when it does not exist. One primary-key read, for the poll."""
    with db.reading(conn) as c:
        row = c.execute("SELECT name FROM classes WHERE id = ?", (class_id,)).fetchone()
    return None if row is None else row["name"]
