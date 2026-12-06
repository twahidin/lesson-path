"""A class's students and their PINs."""

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app import db
from app.core import names
from app.services import classes, sessions
from app.core.errors import Blocked
from app.services.roster import RosterError, RosterLine

PIN_LENGTH = 4
MAX_FAILED = 5
LOCK_MINUTES = 5


def _random_pin() -> str:
    return f"{secrets.randbelow(10 ** PIN_LENGTH):0{PIN_LENGTH}d}"


def _clean_name(raw: str) -> str:
    name = names.clean(raw)
    if not name or len(name) > names.MAX_NAME:
        raise ValueError(f"a name is 1 to {names.MAX_NAME} characters")
    return name


def _insert(conn: sqlite3.Connection, class_id: int, name: str, ref: str) -> int:
    cur = conn.execute(
        "INSERT INTO students (class_id, name, name_key, student_ref, pin, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (class_id, name, names.key(name), ref, _random_pin(), db.now()),
    )
    return int(cur.lastrowid)  # type: ignore[arg-type]


def _taken(conn: sqlite3.Connection, class_id: int) -> set[str]:
    return {
        r[0] for r in conn.execute("SELECT name_key FROM students WHERE class_id = ?", (class_id,))
    }


def add_many(class_id: int, lines: list[RosterLine]) -> list[int]:
    """Add every line or none: RosterError when a name is already in the class."""
    with db.transaction() as conn:
        taken = _taken(conn, class_id)
        problems = [
            f"Line {line.line or i}: {line.name} is already in this class"
            for i, line in enumerate(lines, start=1)
            if names.key(names.clean(line.name)) in taken
        ]
        if problems:
            raise RosterError(problems)
        return [_insert(conn, class_id, names.clean(l.name), l.student_ref) for l in lines]


def add(class_id: int, name: str, student_ref: str = "") -> int:
    """ValueError for a name that is empty or too long; Blocked when it is already taken."""
    name = _clean_name(name)
    with db.transaction() as conn:
        if names.key(name) in _taken(conn, class_id):
            raise Blocked(f"{name} is already in this class")
        return _insert(conn, class_id, name, student_ref.strip())


def _in_class(conn: sqlite3.Connection, class_id: int, student_id: int) -> None:
    row = conn.execute(
        "SELECT 1 FROM students WHERE id = ? AND class_id = ?", (student_id, class_id)
    ).fetchone()
    if row is None:
        raise LookupError("student not found")


def remove(class_id: int, student_id: int) -> None:
    with db.transaction() as conn:
        _in_class(conn, class_id, student_id)
        sessions.revoke_subjects(conn, "student", [student_id])
        conn.execute("DELETE FROM students WHERE id = ?", (student_id,))


def reset_pin(class_id: int, student_id: int) -> str:
    """A fresh PIN; any lock and wrong-PIN count go with the old one."""
    with db.transaction() as conn:
        _in_class(conn, class_id, student_id)
        pin = _random_pin()
        conn.execute(
            "UPDATE students SET pin = ?, failed_pins = 0, locked_until = NULL WHERE id = ?",
            (pin, student_id),
        )
    return pin


def unlock(class_id: int, student_id: int) -> None:
    with db.transaction() as conn:
        _in_class(conn, class_id, student_id)
        conn.execute(
            "UPDATE students SET failed_pins = 0, locked_until = NULL WHERE id = ?", (student_id,)
        )


def list_for(class_id: int) -> list[dict[str, Any]]:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, name, student_ref, pin, locked_until FROM students WHERE class_id = ?"
            " ORDER BY id",
            (class_id,),
        ).fetchall()
    finally:
        conn.close()
    now = datetime.fromisoformat(db.now())
    out = []
    for r in rows:
        d = dict(r)
        # `locked_until` is only cleared lazily, on the student's next attempt, so it can be
        # stale: whether the student is locked right now is decided here, against the clock.
        d["locked"] = d["locked_until"] is not None and datetime.fromisoformat(d["locked_until"]) > now
        out.append(d)
    return out


def get(student_id: int, conn: sqlite3.Connection | None = None) -> sqlite3.Row | None:
    with db.reading(conn) as c:
        return c.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()


@dataclass(frozen=True)
class SignedIn:
    token: str
    student_id: int
    name: str
    class_name: str


@dataclass(frozen=True)
class BadPin:
    tries_left: int


@dataclass(frozen=True)
class Locked:
    until: str


@dataclass(frozen=True)
class NotFound:
    """`what` is "class" (no class has that code) or "student" (not in that class)."""

    what: str


def _fmt(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sign_in(code: str, student_id: int, pin: str) -> SignedIn | BadPin | Locked | NotFound:
    """Check a PIN. The lock is checked first (even the right PIN is refused while locked, and a
    wrong one adds nothing); once it has passed the count starts again from zero. A PIN that is
    not exactly four digits is a wrong PIN. The session is issued after the transaction closes:
    `sessions.issue` writes in a transaction of its own."""
    cls = classes.by_code(code)
    if cls is None:
        return NotFound("class")
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT id, name, pin, failed_pins, locked_until FROM students"
            " WHERE id = ? AND class_id = ?",
            (student_id, cls["id"]),
        ).fetchone()
        if row is None:
            return NotFound("student")
        now = datetime.fromisoformat(db.now())
        failed = row["failed_pins"]
        if row["locked_until"] is not None:
            if datetime.fromisoformat(row["locked_until"]) > now:
                return Locked(row["locked_until"])
            failed = 0  # the lock has run out: a fresh set of tries
            conn.execute(
                "UPDATE students SET failed_pins = 0, locked_until = NULL WHERE id = ?",
                (student_id,),
            )
        well_formed = len(pin) == PIN_LENGTH and pin.isascii() and pin.isdigit()
        if well_formed and secrets.compare_digest(pin, row["pin"]):
            conn.execute("UPDATE students SET failed_pins = 0 WHERE id = ?", (student_id,))
            outcome: SignedIn | BadPin | Locked = SignedIn("", row["id"], row["name"], cls["name"])
        else:
            failed += 1
            if failed >= MAX_FAILED:
                until = _fmt(now + timedelta(minutes=LOCK_MINUTES))
                conn.execute(
                    "UPDATE students SET failed_pins = ?, locked_until = ? WHERE id = ?",
                    (failed, until, student_id),
                )
                return Locked(until)
            conn.execute("UPDATE students SET failed_pins = ? WHERE id = ?", (failed, student_id))
            return BadPin(MAX_FAILED - failed)
    token = sessions.issue("student", student_id)
    return SignedIn(token, outcome.student_id, outcome.name, outcome.class_name)
