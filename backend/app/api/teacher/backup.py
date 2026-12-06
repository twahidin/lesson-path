"""The admin's database download: `get_admin` guards the router."""

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app import db
from app.api.deps import get_admin
from app.services import backup

router = APIRouter(
    prefix="/api/teacher/backup",
    tags=["teacher"],
    dependencies=[Depends(get_admin)],
)


@router.get("")
def download() -> FileResponse:
    """A snapshot of the database as a file, `tlp-YYYYMMDD-HHMM.sqlite` (UTC, from `db.now()`).
    The copy is made in a temporary directory that is removed once it has been sent."""
    stamp = db.now()
    name = f"tlp-{stamp[:4]}{stamp[5:7]}{stamp[8:10]}-{stamp[11:13]}{stamp[14:16]}.sqlite"
    tmp = tempfile.TemporaryDirectory(prefix="tlp-backup-")
    path = Path(tmp.name) / name
    try:
        backup.copy_to(path)
    except BaseException:
        tmp.cleanup()
        raise
    return FileResponse(
        path,
        media_type="application/vnd.sqlite3",
        filename=name,
        background=BackgroundTask(tmp.cleanup),
    )
