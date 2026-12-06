"""The student's poll, moves and handout. Who is asking comes from the bearer token alone: no
route here takes a class, run or student id from the path, the query or the body."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, StrictInt, StrictStr

from app import db
from app.api.deps import Student, get_student
from app.core.errors import Blocked
from app.services import answers, classes, members, runs, snapshot

router = APIRouter(prefix="/api/student", tags=["student"])

Me = Annotated[Student, Depends(get_student)]

NO_LIVE = "There's no live lesson right now"


class MoveIn(BaseModel):
    position: StrictInt  # a bool is an int in Python; StrictInt refuses it


class OpenedIn(BaseModel):
    step_id: StrictInt


SQLITE_INT_MAX = 2**63 - 1  # a larger id or seq could not even be looked up: 422, not 500


class AnswerIn(BaseModel):
    blank_id: Annotated[StrictInt, Field(ge=1, le=SQLITE_INT_MAX)]
    value: StrictStr  # its length is the service's rule (`answers.MAX_VALUE_CHARS`)
    seq: Annotated[StrictInt, Field(ge=0, le=SQLITE_INT_MAX)]


class AnswersIn(BaseModel):
    client: Annotated[StrictStr, Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")]  # the tab's id
    answers: Annotated[list[AnswerIn], Field(max_length=100)]


def _live_run_id(student: Student) -> int:
    live = runs.live_for_class(student.class_id)
    if live is None:
        raise Blocked(NO_LIVE)
    return int(live["id"])


@router.get("/state")
def state(
    student: Me, run_rev: Annotated[int, Query()] = -1, me_rev: Annotated[int, Query()] = -1
) -> dict[str, Any]:
    """Always 200. `run` and `me` ride along only when their revision differs from the one the
    device already holds, so an unchanged poll is a few indexed reads and a short body."""
    out: dict[str, Any] = {
        "server_time": db.now(),
        "class_name": classes.name_of(student.class_id),
        "run_id": None,
    }
    live = runs.live_for_class(student.class_id)
    if live is None:
        return out
    run_id = int(live["id"])
    out["run_id"] = run_id
    members.touch(run_id, student.id)
    snap = snapshot.run(run_id)
    if snap["rev"] != run_rev:
        out["run"] = snap
    mine = members.snapshot(run_id, student.id)
    if mine["rev"] != me_rev:
        out["me"] = mine
    return out


@router.post("/move")
def move(body: MoveIn, student: Me) -> dict[str, Any]:
    run_id = _live_run_id(student)
    try:
        members.move_self(run_id, student.id, body.position)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return {"me": members.snapshot(run_id, student.id)}


@router.post("/opened", status_code=204)
def opened(body: OpenedIn, student: Me) -> Response:
    run_id = _live_run_id(student)
    try:
        members.opened(run_id, student.id, body.step_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="That step isn't in this lesson") from None
    return Response(status_code=204)


@router.get("/handout")
def handout(student: Me) -> dict[str, Any]:
    """The live run's handout with the student's own answers; the right answers only once the
    teacher has released them. Step locks do not apply to the handout."""
    run_id = _live_run_id(student)
    try:
        return answers.student_view(run_id, student.id)
    except LookupError:
        raise HTTPException(status_code=404, detail=answers.NO_HANDOUT) from None


@router.post("/handout/answers")
def save_answers(body: AnswersIn, student: Me) -> dict[str, list[int]]:
    """Save blanks as the student types: `{saved, ignored}`. The run is the class's live one,
    or the one that ended within `runs.GRACE_S`, so a last save typed before the end lands."""
    run = runs.writable_for_class(student.class_id)
    if run is None:
        raise Blocked(NO_LIVE)
    items = [(a.blank_id, a.value, a.seq) for a in body.answers]
    try:
        return answers.save(int(run["id"]), student.id, body.client, items)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
