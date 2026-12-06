"""Shared request dependencies: who is calling, resolved from the bearer token alone."""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import db
from app.services import sessions, students, teachers

_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, headers={"WWW-Authenticate": "Bearer"}, detail="unauthorized")


class ReadConn:
    """One read connection per request, opened on first use and closed when the request ends, so
    a poll's auth and its reads share it. A route that never reads through it opens nothing."""

    def __init__(self) -> None:
        self._conn: sqlite3.Connection | None = None

    def __call__(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = db.connect()
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def read_conn() -> Iterator[ReadConn]:
    rc = ReadConn()
    try:
        yield rc
    finally:
        rc.close()


Reads = Annotated[ReadConn, Depends(read_conn)]  # FastAPI caches it: one per request


def get_teacher(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    rc: Annotated[ReadConn | None, Depends(read_conn)] = None,
) -> int:
    """The teacher id behind the bearer token, or 401."""
    if credentials is None:
        raise _unauthorized()
    tid = sessions.resolve(credentials.credentials, "teacher", rc() if rc else None)
    if tid is None:
        raise _unauthorized()
    return tid


def get_admin(tid: int = Depends(get_teacher)) -> int:
    """The teacher id when that account is the admin, else 403 (401 when the account is gone:
    `get_teacher` resolves a session, this resolves the account behind it)."""
    teacher = teachers.get(tid)
    if teacher is None:
        raise _unauthorized()
    if not teacher["is_admin"]:
        raise HTTPException(status_code=403, detail="only the admin can do that")
    return tid


@dataclass(frozen=True)
class Student:
    id: int
    class_id: int
    name: str


def get_student(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    rc: Annotated[ReadConn | None, Depends(read_conn)] = None,
) -> Student:
    """The student behind the bearer token, or 401 (also when the student has been deleted)."""
    if credentials is None:
        raise _unauthorized()
    sid = sessions.resolve(credentials.credentials, "student", rc() if rc else None)
    row = students.get(sid, rc() if rc else None) if sid is not None else None
    if row is None:
        raise _unauthorized()
    return Student(id=row["id"], class_id=row["class_id"], name=row["name"])
