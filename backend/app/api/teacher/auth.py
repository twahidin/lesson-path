from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import get_teacher
from app.services import sessions, teachers

router = APIRouter(prefix="/api/teacher", tags=["teacher"])


class LoginIn(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(body: LoginIn) -> dict[str, str]:
    tid = teachers.authenticate(body.username, body.password)
    if tid is None:
        raise HTTPException(status_code=401, detail="invalid credentials")
    return {"token": sessions.issue("teacher", tid)}


@router.get("/me")
def me(tid: int = Depends(get_teacher)) -> dict[str, Any]:
    teacher = teachers.get(tid)
    if teacher is None:  # account deleted while the session was live
        raise HTTPException(status_code=401, detail="unauthorized")
    return teacher
