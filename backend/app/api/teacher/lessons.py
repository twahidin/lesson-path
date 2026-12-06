"""A teacher's lessons: deck upload and the ordered steps. Every id is checked against the
caller; not theirs is 404."""

import tempfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel

from app import modules
from app.api.deps import get_teacher
from app.core.errors import UserFacingError
from app.services import decks, handouts, interactives, lessons

router = APIRouter(prefix="/api/teacher/lessons", tags=["teacher"])

Teacher = Annotated[int, Depends(get_teacher)]

MAX_UPLOAD = 50 * 1024 * 1024
CHUNK = 1024 * 1024


class TitleIn(BaseModel):
    title: str


class StepsIn(BaseModel):
    steps: list[dict[str, Any]]


def _owned(tid: int, lid: int) -> Any:
    try:
        return lessons.get_owned(tid, lid)
    except LookupError:
        raise HTTPException(status_code=404, detail="lesson not found") from None


def _invalid(e: ValueError) -> HTTPException:
    return HTTPException(status_code=422, detail=str(e))


def _module_types() -> list[dict[str, str]]:
    return [{"type": m.type, "label": m.label} for m in modules.REGISTRY.values()]


def _detail(lid: int, row: Any) -> dict[str, Any]:
    return {
        "id": lid,
        "title": row["title"],
        "deck": decks.view(lid),
        "handout": handouts.summary(lid),
        "steps": lessons.steps(lid),
        "problems": lessons.problems(lid),
        "module_types": _module_types(),
    }


@router.get("")
def list_lessons(tid: Teacher) -> list[dict[str, Any]]:
    return lessons.list_for(tid)


@router.post("", status_code=201)
def create(body: TitleIn, tid: Teacher) -> dict[str, Any]:
    try:
        lid = lessons.create(tid, body.title)
    except ValueError as e:
        raise _invalid(e) from None
    return {"id": lid, "title": lessons.get_owned(tid, lid)["title"]}


@router.get("/{lid}")
def detail(lid: int, tid: Teacher) -> dict[str, Any]:
    return _detail(lid, _owned(tid, lid))


@router.patch("/{lid}")
def rename(lid: int, body: TitleIn, tid: Teacher) -> dict[str, Any]:
    try:
        lessons.rename(tid, lid, body.title)
    except LookupError:
        raise HTTPException(status_code=404, detail="lesson not found") from None
    except ValueError as e:
        raise _invalid(e) from None
    return {"id": lid, "title": lessons.get_owned(tid, lid)["title"]}


@router.delete("/{lid}", status_code=204)
def delete(lid: int, tid: Teacher) -> Response:
    try:
        lessons.delete(tid, lid)
    except LookupError:
        raise HTTPException(status_code=404, detail="lesson not found") from None
    return Response(status_code=204)


@router.put("/{lid}/deck", status_code=202)
def upload_deck(lid: int, file: UploadFile, tid: Teacher) -> dict[str, Any]:
    _owned(tid, lid)
    if not (file.filename or "").lower().endswith(".pptx"):
        raise HTTPException(status_code=415, detail="Upload a PowerPoint file (.pptx).")
    with tempfile.NamedTemporaryFile(suffix=".pptx") as tmp:
        size = 0
        while chunk := file.file.read(CHUNK):
            size += len(chunk)
            if size > MAX_UPLOAD:
                raise HTTPException(status_code=413, detail="That file is over 50 MB.")
            tmp.write(chunk)
        tmp.flush()
        job_id = decks.begin(tid, lid, Path(tmp.name))  # Blocked answers 409 via the app handler
    return {"job_id": job_id, "deck": decks.view(lid)}


@router.post("/{lid}/interactives")
def upload_interactive(lid: int, file: UploadFile, tid: Teacher) -> dict[str, Any]:
    _owned(tid, lid)
    data = file.file.read(interactives.MAX_BYTES + 1)  # one byte over is enough to refuse it
    try:
        return interactives.store(tid, lid, data, file.filename or "")
    except interactives.NotHtml:
        raise HTTPException(status_code=415, detail="Upload an HTML file (.html).") from None
    except interactives.TooLarge:
        raise HTTPException(status_code=413, detail="That file is over 5 MB.") from None
    except UserFacingError as e:
        raise HTTPException(status_code=422, detail=e.message) from None


@router.put("/{lid}/steps")
def put_steps(lid: int, body: StepsIn, tid: Teacher) -> dict[str, Any]:
    _owned(tid, lid)
    try:
        saved = lessons.replace_steps(tid, lid, body.steps)
    except lessons.StepInvalid as e:
        raise HTTPException(
            status_code=422, detail={"step": e.index, "message": e.message}
        ) from None
    return {"steps": saved, "problems": lessons.problems(lid)}
