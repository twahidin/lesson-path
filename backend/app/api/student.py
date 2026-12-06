"""The student's poll, moves, handout and interactive steps. Who is asking comes from the bearer
token alone: no route here takes a class, run or student id from the path, the query or the
body."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from app import db
from app.api.deps import Reads, Student, get_student
from app.core.errors import Blocked
from app.services import answers, classes, members, runs, snapshot, step_states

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


StepId = Annotated[StrictInt, Field(ge=1, le=SQLITE_INT_MAX)]
Number = Annotated[StrictFloat, Field(allow_inf_nan=False)]  # an int is taken, a bool is not
MAX_DROPPED = 1_000_000  # per report: a page flooding calls is counted, but not without bound


class ScoreIn(BaseModel):
    points: Number
    max: Number


class EventIn(BaseModel):
    # Not checked here: the service drops a bad event and counts it, so one bad event never
    # refuses the report that carries the page's progress.
    name: Any = None
    data: Any = None


class ReportIn(BaseModel):
    step_id: StepId
    progress: Number | None = None
    score: ScoreIn | None = None
    completed: StrictBool = False
    events: Annotated[list[EventIn], Field(max_length=50)] = []
    dropped: Annotated[StrictInt, Field(ge=0, le=MAX_DROPPED)] = 0
    seconds: StrictInt = 0  # 0 to 120: the service's rule, answered 422 with its reason


class SaveStateIn(BaseModel):
    step_id: StepId
    state: Any


class LoadStateIn(BaseModel):
    step_id: StepId


def _live_run_id(student: Student) -> int:
    live = runs.live_for_class(student.class_id)
    if live is None:
        raise Blocked(NO_LIVE)
    return int(live["id"])


def _writable_run_id(student: Student) -> int:
    """The class's live run, or the one that ended within `runs.GRACE_S`, so the last write
    made before the end lands."""
    run = runs.writable_for_class(student.class_id)
    if run is None:
        raise Blocked(NO_LIVE)
    return int(run["id"])


@router.get("/state")
def state(
    student: Me, rc: Reads, run_rev: Annotated[int, Query()] = -1, me_rev: Annotated[int, Query()] = -1
) -> dict[str, Any]:
    """Always 200. `run` and `me` ride along only when their revision differs from the one the
    device already holds, so an unchanged poll is a few indexed reads and a short body."""
    out: dict[str, Any] = {
        "server_time": db.now(),
        "class_name": classes.name_of(student.class_id, rc()),
        "run_id": None,
    }
    live = runs.live_for_class(student.class_id, rc())
    if live is None:
        return out
    run_id = int(live["id"])
    out["run_id"] = run_id
    members.touch(run_id, student.id, rc())
    snap = snapshot.run(run_id, rc())
    if snap["rev"] != run_rev:
        out["run"] = snap
    mine = members.snapshot(run_id, student.id, rc())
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
    run_id = _writable_run_id(student)
    items = [(a.blank_id, a.value, a.seq) for a in body.answers]
    try:
        return answers.save(run_id, student.id, body.client, items)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.post("/steps/report", status_code=204)
def report_step(body: ReportIn, student: Me) -> Response:
    """What an interactive page reported since the last report. A step that is open or in
    review takes it; a locked one answers 409."""
    run_id = _writable_run_id(student)
    try:
        step_states.report(
            run_id, student.id, body.step_id,
            progress=body.progress,
            score=None if body.score is None else (body.score.points, body.score.max),
            completed=body.completed,
            events=[(e.name, e.data) for e in body.events],
            dropped=body.dropped,
            seconds=body.seconds,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return Response(status_code=204)


@router.post("/steps/save", status_code=204)
def save_step_state(body: SaveStateIn, student: Me) -> Response:
    run_id = _writable_run_id(student)
    try:
        step_states.save(run_id, student.id, body.step_id, body.state)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return Response(status_code=204)


@router.post("/steps/load")
def load_step_state(body: LoadStateIn, student: Me) -> dict[str, Any]:
    """`{state}`: what the student last saved on the step, null before any save."""
    run_id = _writable_run_id(student)
    try:
        return {"state": step_states.load(run_id, student.id, body.step_id)}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
