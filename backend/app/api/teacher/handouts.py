"""A lesson's handout: upload the teacher's Word copy (the first or a new version), read it back
for review, remove it. The lesson id is checked against the caller; not theirs is 404."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile

from app.api.deps import get_teacher
from app.services import handouts, lessons
from app.services.docx_reader import DocxError

router = APIRouter(prefix="/api/teacher/lessons", tags=["teacher"])

Teacher = Annotated[int, Depends(get_teacher)]

MAX_UPLOAD = 20 * 1024 * 1024
CHUNK = 1024 * 1024


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="lesson not found")


def _owned(tid: int, lid: int) -> None:
    try:
        lessons.get_owned(tid, lid)
    except LookupError:
        raise _not_found() from None


@router.put("/{lid}/handout")
def upload(lid: int, file: UploadFile, tid: Teacher) -> dict[str, Any]:
    """A plain `def`: FastAPI runs it on the thread pool, so reading the Word file never holds
    up the event loop."""
    _owned(tid, lid)
    name = file.filename or ""
    if not name.lower().endswith(".docx"):
        raise HTTPException(status_code=415, detail="Upload a Word file (.docx).")
    chunks, size = [], 0
    while chunk := file.file.read(CHUNK):
        size += len(chunk)
        if size > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="That file is over 20 MB.")
        chunks.append(chunk)
    try:
        return handouts.import_docx(tid, lid, b"".join(chunks), name)  # Blocked answers 409
    except LookupError:
        raise _not_found() from None
    except DocxError as e:
        raise HTTPException(status_code=422, detail=e.message) from None


@router.get("/{lid}/handout")
def get_handout(lid: int, tid: Teacher) -> dict[str, Any]:
    _owned(tid, lid)
    view = handouts.teacher_view(lid)
    if view is None:
        raise HTTPException(status_code=404, detail="This lesson has no handout")
    return view


@router.delete("/{lid}/handout", status_code=204)
def remove(lid: int, tid: Teacher) -> Response:
    try:
        handouts.remove(tid, lid)  # Blocked answers 409
    except LookupError:
        raise _not_found() from None
    return Response(status_code=204)
