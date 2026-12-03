"""Teacher accounts, the admin's alone: `get_admin` guards the router."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, StringConstraints

from app.api.deps import get_admin
from app.services import teachers

router = APIRouter(
    prefix="/api/teacher/accounts",
    tags=["teacher"],
    dependencies=[Depends(get_admin)],
)

Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AccountIn(BaseModel):
    username: Username
    password: str


@router.get("")
def list_accounts() -> list[dict[str, Any]]:
    return teachers.list_all()


@router.post("", status_code=201)
def create(body: AccountIn) -> dict[str, int]:
    """A plain teacher (never an admin: the admin comes from the environment). 409 on a
    taken username, 422 on a password that is empty or over 72 bytes."""
    try:
        tid = teachers.create(body.username, body.password)
    except ValueError as e:
        if "already exists" in str(e):
            raise HTTPException(status_code=409, detail="that username is taken") from None
        raise HTTPException(status_code=422, detail=str(e)) from None
    return {"id": tid}


@router.delete("/{teacher_id}", status_code=204)
def delete(teacher_id: int) -> Response:
    try:
        teachers.delete(teacher_id)
    except teachers.IsAdmin:
        raise HTTPException(status_code=409, detail="the admin account cannot be deleted") from None
    except LookupError:
        raise HTTPException(status_code=404, detail="teacher not found") from None
    return Response(status_code=204)
