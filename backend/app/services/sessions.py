"""Bearer sessions over the `sessions` table.

Only the SHA-256 digest of a token is stored. Expiry is computed from `db.now()`
so tests can move the clock. An expired row is ignored by `resolve` (not deleted:
the read path never writes); `revoke_subject` and `revoke_subjects` are the only things that
remove rows.
"""

import sqlite3
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Literal

from app import db
from app.core import security

Scope = Literal["student", "teacher"]

STUDENT_TTL = timedelta(hours=12)
TEACHER_TTL = timedelta(hours=12)
_TTL: dict[str, timedelta] = {
    "student": STUDENT_TTL,
    "teacher": TEACHER_TTL,
}


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def _format(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def issue(scope: Scope, subject_id: int) -> str:
    """Mint a session and return the raw token (the only time it exists in the clear)."""
    token = security.new_token()
    created = db.now()
    expires = _format(_parse(created) + _TTL[scope])
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, scope, subject_id, expires_at, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (security.hash_token(token), scope, subject_id, expires, created),
        )
    return token


def resolve(token: str, scope: Scope, conn: sqlite3.Connection | None = None) -> int | None:
    """The subject id for a live session of this scope, else None. Reads on `conn` when given."""
    with db.reading(conn) as c:
        row = c.execute(
            "SELECT subject_id, expires_at FROM sessions WHERE token_hash = ? AND scope = ?",
            (security.hash_token(token), scope),
        ).fetchone()
    if row is None or _parse(row["expires_at"]) <= _parse(db.now()):
        return None
    return row["subject_id"]


def revoke_subject(scope: Scope, subject_id: int) -> None:
    with db.transaction() as conn:
        conn.execute(
            "DELETE FROM sessions WHERE scope = ? AND subject_id = ?", (scope, subject_id)
        )


def revoke_subjects(conn: sqlite3.Connection, scope: Scope, subject_ids: Iterable[int]) -> None:
    """`revoke_subject` for many, on the caller's open transaction: a delete revokes the sessions
    of the subjects it removes in the same transaction, so no one can sign in between and keep
    a token for an id SQLite may hand to the next person."""
    conn.executemany(
        "DELETE FROM sessions WHERE scope = ? AND subject_id = ?",
        [(scope, sid) for sid in subject_ids],
    )
