"""Teacher accounts. The admin is seeded from the environment at start-up (`ensure`, called
from the lifespan); the admin creates the others from the console; the CLI can still create one.
There is no sign-up route."""

import sqlite3

from app import db
from app.core import security
from app.services import sessions

MAX_PASSWORD_BYTES = 72  # bcrypt's limit; bcrypt 5 raises ValueError beyond it


def _usable(password: str) -> bool:
    return 0 < len(password.encode()) <= MAX_PASSWORD_BYTES


def _check(username: str, password: str) -> None:
    if not username.strip():
        raise ValueError("username must not be empty")
    if not _usable(password):
        raise ValueError(f"password must be 1 to {MAX_PASSWORD_BYTES} bytes")


def create(username: str, password: str, *, is_admin: bool = False) -> int:
    """Create an account and return its id. ValueError on a duplicate username or an
    unusable password (empty, or over 72 bytes)."""
    _check(username, password)
    pw_hash = security.hash_password(password)
    try:
        with db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO teachers (username, password_hash, is_admin, created_at)"
                " VALUES (?, ?, ?, ?)",
                (username, pw_hash, int(is_admin), db.now()),
            )
            return int(cur.lastrowid)  # type: ignore[arg-type]
    except sqlite3.IntegrityError as e:
        raise ValueError(f"teacher {username!r} already exists") from e


def ensure(username: str, password: str, *, is_admin: bool = False) -> str:
    """Make the account exist with exactly this password (and admin flag): "created" when it
    was missing, "updated" when its password or flag differed, "unchanged" otherwise. The
    start-up seed, so a changed TLP_ADMIN_PASSWORD is the new password on the next deploy.
    Same ValueErrors as `create`; never re-hashes a password that already matches."""
    _check(username, password)
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, password_hash, is_admin FROM teachers WHERE username = ?", (username,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        create(username, password, is_admin=is_admin)
        return "created"
    same_password = security.verify_password(password, row["password_hash"])
    if same_password and bool(row["is_admin"]) == is_admin:
        return "unchanged"
    pw_hash = row["password_hash"] if same_password else security.hash_password(password)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE teachers SET password_hash = ?, is_admin = ? WHERE id = ?",
            (pw_hash, int(is_admin), row["id"]),
        )
    return "updated"


def authenticate(username: str, password: str) -> int | None:
    """The teacher id when the credentials match, else None (never raises)."""
    if not _usable(password):
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, password_hash FROM teachers WHERE username = ?", (username,)
        ).fetchone()
    finally:
        conn.close()
    if row is None or not security.verify_password(password, row["password_hash"]):
        return None
    return int(row["id"])


class IsAdmin(ValueError):
    """Deleting the admin account was asked for; it comes from the environment and stays."""


def list_all() -> list[dict[str, object]]:
    """Every account in creation order: {id, username, is_admin, created_at}."""
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, username, is_admin, created_at FROM teachers ORDER BY id"
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "id": r["id"],
            "username": r["username"],
            "is_admin": bool(r["is_admin"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def delete(teacher_id: int) -> None:
    """Remove the account and every session it holds, in one transaction, so its bearer token
    opens nothing from the next request. LookupError when there is no such account; IsAdmin
    (a ValueError) for an admin account."""
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT is_admin FROM teachers WHERE id = ?", (teacher_id,)
        ).fetchone()
        if row is None:
            raise LookupError(f"teacher {teacher_id} does not exist")
        if row["is_admin"]:
            raise IsAdmin("the admin account cannot be deleted")
        conn.execute(
            "DELETE FROM sessions WHERE scope = 'teacher' AND subject_id = ?", (teacher_id,)
        )
        # the delete cascades through their classes to the students: revoke those tokens too
        sessions.revoke_subjects(
            conn,
            "student",
            [
                r[0]
                for r in conn.execute(
                    "SELECT s.id FROM students s JOIN classes c ON c.id = s.class_id"
                    " WHERE c.teacher_id = ?",
                    (teacher_id,),
                )
            ],
        )
        conn.execute("DELETE FROM teachers WHERE id = ?", (teacher_id,))


def get(teacher_id: int) -> dict[str, object] | None:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, username, is_admin FROM teachers WHERE id = ?", (teacher_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {"id": row["id"], "username": row["username"], "is_admin": bool(row["is_admin"])}
