"""A teacher's runs: start a lesson with a class, lead it, end it. Every id is checked against
the caller; not theirs is 404. Each write answers the new snapshot so the console applies it at
once; speaker notes travel separately, read once."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import Reads, get_teacher
from app import db
from app.modules import REGISTRY
from app.services import answers, dashboard, decks, runs, snapshot, timers

router = APIRouter(prefix="/api/teacher/runs", tags=["teacher"])

Teacher = Annotated[int, Depends(get_teacher)]


class StartIn(BaseModel):
    lesson_id: int
    class_id: int


class MoveIn(BaseModel):
    direction: Literal["next", "back"]
    expected_step: int
    expected_slide: int


class GotoIn(BaseModel):
    step: int
    slide: int | None = None


class StretchIn(BaseModel):
    first: int
    last: int


class CloseIn(BaseModel):
    to: int | None = None


class SecondsIn(BaseModel):
    seconds: int


def _owned(tid: int, rid: int, conn: Any = None) -> Any:
    try:
        return runs.get_owned(tid, rid, conn)
    except LookupError:
        raise HTTPException(status_code=404, detail="run not found") from None


def _answer(rid: int) -> dict[str, Any]:
    return {"run": snapshot.run(rid)}


def _write(tid: int, rid: int, action: Any) -> dict[str, Any]:
    """Check ownership, run `action` (Blocked answers 409 via the app handler), answer the
    snapshot."""
    _owned(tid, rid)
    try:
        action()
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    return _answer(rid)


@router.post("", status_code=201)
def start(body: StartIn, tid: Teacher) -> dict[str, int]:
    try:
        return {"id": runs.start(tid, body.lesson_id, body.class_id)}
    except LookupError:
        raise HTTPException(status_code=404, detail="lesson or class not found") from None


@router.get("")
def list_runs(tid: Teacher, live: int = 0) -> list[dict[str, Any]]:
    return runs.list_for(tid, live_only=bool(live))


@router.get("/{rid}/live")
def live(rid: int, tid: Teacher, rc: Reads, rev: int = -1) -> dict[str, Any]:
    """The console's poll: `run` only when its revision differs from `rev`, the dashboard every
    time (online status moves with the clock). 200 for an ended run too."""
    _owned(tid, rid, rc())
    try:
        snap = snapshot.run(rid, rc())
        body: dict[str, Any] = {"server_time": db.now()}
        if snap["rev"] != rev:
            body["run"] = snap
        body["dashboard"] = dashboard.live(rid, rc())
    except LookupError:
        raise HTTPException(status_code=404, detail="run not found") from None
    return body


@router.get("/{rid}/notes")
def notes(rid: int, tid: Teacher) -> list[dict[str, Any]]:
    row = _owned(tid, rid)
    deck = decks.view(row["lesson_id"])
    return [{"position": s["position"], "notes": s["notes"]} for s in deck["slides"]] if deck else []


def _detail_hook(row: Any, sid: int, hook: str) -> Any:
    """The module hook `hook` of the type of step `sid` in the run's lesson. 404 for a step that
    is not in the lesson, or whose module has no such hook. Dispatch is by registry, never by
    type name."""
    conn = db.connect()
    try:
        step = conn.execute(
            "SELECT type FROM steps WHERE id = ? AND lesson_id = ?", (sid, row["lesson_id"])
        ).fetchone()
    finally:
        conn.close()
    module = None if step is None else REGISTRY.get(step["type"])
    found = getattr(module, hook, None)
    if found is None:
        raise HTTPException(status_code=404, detail="no detail for that step")
    return module, found


@router.get("/{rid}/steps/{sid}")
def step_detail(rid: int, sid: int, tid: Teacher) -> dict[str, Any]:
    """The detail panel's figures for one step, as its module shapes them."""
    module, detail = _detail_hook(_owned(tid, rid), sid, "detail")
    try:
        return {"type": module.type, "detail": detail(rid, sid)}
    except LookupError:
        raise HTTPException(status_code=404, detail="no detail for that step") from None


@router.get("/{rid}/steps/{sid}/students/{stid}/events")
def step_student_events(rid: int, sid: int, stid: int, tid: Teacher) -> dict[str, Any]:
    """One student's events on a step, newest first, at most 200."""
    _, events = _detail_hook(_owned(tid, rid), sid, "student_events")
    try:
        return {"events": events(rid, sid, stid)}
    except LookupError:
        raise HTTPException(status_code=404, detail="no such student or step") from None


@router.get("/{rid}/handout")
def handout(rid: int, tid: Teacher) -> dict[str, Any]:
    """The run's notes for the teacher: each blank's accepted answers and how the class did."""
    _owned(tid, rid)
    try:
        return answers.teacher_detail(rid)
    except LookupError:
        raise HTTPException(status_code=404, detail="no handout") from None


@router.post("/{rid}/move")
def move(rid: int, body: MoveIn, tid: Teacher) -> dict[str, Any]:
    return _write(
        tid, rid, lambda: runs.move(rid, body.direction, (body.expected_step, body.expected_slide))
    )


@router.post("/{rid}/goto")
def goto(rid: int, body: GotoIn, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: runs.go_to(rid, body.step, body.slide))


@router.post("/{rid}/stretch")
def open_stretch(rid: int, body: StretchIn, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: runs.open_stretch(rid, body.first, body.last))


@router.post("/{rid}/stretch/close")
def close_stretch(rid: int, body: CloseIn, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: runs.close_stretch(rid, body.to))


@router.post("/{rid}/timer")
def set_timer(rid: int, body: SecondsIn, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: timers.set_for_run(rid, body.seconds))


@router.post("/{rid}/timer/extend")
def extend_timer(rid: int, body: SecondsIn, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: timers.extend(rid, body.seconds))


@router.delete("/{rid}/timer")
def clear_timer(rid: int, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: timers.clear(rid))


@router.post("/{rid}/end")
def end(rid: int, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: runs.end(rid))


@router.post("/{rid}/reopen")
def reopen(rid: int, tid: Teacher) -> dict[str, Any]:
    return _write(tid, rid, lambda: runs.reopen(rid))


@router.post("/{rid}/release")
def release(rid: int, tid: Teacher) -> dict[str, Any]:
    """Release the run's answers (once; a second press changes nothing). Works on an ended
    run."""
    return _write(tid, rid, lambda: answers.release(rid))
