"""Shared request dependencies: who is calling, resolved from the bearer token alone."""

from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services import sessions, students, teachers

_bearer = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(status_code=401, headers={"WWW-Authenticate": "Bearer"}, detail="unauthorized")


def get_teacher(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> int:
    """The teacher id behind the bearer token, or 401."""
    if credentials is None:
        raise _unauthorized()
    tid = sessions.resolve(credentials.credentials, "teacher")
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
) -> Student:
    """The student behind the bearer token, or 401 (also when the student has been deleted)."""
    if credentials is None:
        raise _unauthorized()
    sid = sessions.resolve(credentials.credentials, "student")
    row = students.get(sid) if sid is not None else None
    if row is None:
        raise _unauthorized()
    return Student(id=row["id"], class_id=row["class_id"], name=row["name"])
