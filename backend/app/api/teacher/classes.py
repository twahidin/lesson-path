"""A teacher's classes and rosters. Every id is checked against the caller; not theirs is 404."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.api.deps import get_teacher
from app.services import classes, roster, students

router = APIRouter(prefix="/api/teacher/classes", tags=["teacher"])

Teacher = Annotated[int, Depends(get_teacher)]


class NameIn(BaseModel):
    name: str


class RosterIn(BaseModel):
    text: str


class StudentIn(BaseModel):
    name: str
    student_ref: str = ""


def _owned(tid: int, cid: int) -> Any:
    try:
        return classes.get_owned(tid, cid)
    except LookupError:
        raise HTTPException(status_code=404, detail="class not found") from None


def _invalid(e: ValueError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(e))


@router.get("")
def list_classes(tid: Teacher) -> list[dict[str, Any]]:
    return classes.list_for(tid)


@router.post("", status_code=201)
def create(body: NameIn, tid: Teacher) -> dict[str, Any]:
    try:
        cid = classes.create(tid, body.name)
    except ValueError as e:
        raise _invalid(e) from None
    row = classes.get_owned(tid, cid)
    return {"id": cid, "name": row["name"], "code": row["code"]}


@router.get("/{cid}")
def detail(cid: int, tid: Teacher) -> dict[str, Any]:
    row = _owned(tid, cid)
    return {
        "id": cid,
        "name": row["name"],
        "code": row["code"],
        "students": students.list_for(cid),
    }


@router.patch("/{cid}")
def rename(cid: int, body: NameIn, tid: Teacher) -> dict[str, Any]:
    try:
        classes.rename(tid, cid, body.name)
    except LookupError:
        raise HTTPException(status_code=404, detail="class not found") from None
    except ValueError as e:
        raise _invalid(e) from None
    return {"id": cid, "name": classes.get_owned(tid, cid)["name"]}


@router.delete("/{cid}", status_code=204)
def delete(cid: int, tid: Teacher) -> Response:
    try:
        classes.delete(tid, cid)
    except LookupError:
        raise HTTPException(status_code=404, detail="class not found") from None
    return Response(status_code=204)


@router.post("/{cid}/roster", status_code=201)
def add_roster(cid: int, body: RosterIn, tid: Teacher) -> list[dict[str, Any]]:
    _owned(tid, cid)
    try:
        students.add_many(cid, roster.parse(body.text))
    except roster.RosterError as e:
        raise HTTPException(status_code=422, detail={"problems": e.problems}) from None
    return students.list_for(cid)


@router.post("/{cid}/students", status_code=201)
def add_student(cid: int, body: StudentIn, tid: Teacher) -> dict[str, Any]:
    _owned(tid, cid)
    try:
        sid = students.add(cid, body.name, body.student_ref)
    except ValueError as e:
        raise _invalid(e) from None
    return next(s for s in students.list_for(cid) if s["id"] == sid)


def _student_action(tid: int, cid: int, sid: int, action: Any) -> Any:
    _owned(tid, cid)
    try:
        return action(cid, sid)
    except LookupError:
        raise HTTPException(status_code=404, detail="student not found") from None


@router.delete("/{cid}/students/{sid}", status_code=204)
def remove_student(cid: int, sid: int, tid: Teacher) -> Response:
    _student_action(tid, cid, sid, students.remove)
    return Response(status_code=204)


@router.post("/{cid}/students/{sid}/pin")
def reset_pin(cid: int, sid: int, tid: Teacher) -> dict[str, str]:
    return {"pin": _student_action(tid, cid, sid, students.reset_pin)}


@router.post("/{cid}/students/{sid}/unlock", status_code=204)
def unlock(cid: int, sid: int, tid: Teacher) -> Response:
    _student_action(tid, cid, sid, students.unlock)
    return Response(status_code=204)
