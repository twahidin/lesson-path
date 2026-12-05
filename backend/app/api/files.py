import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services import files

router = APIRouter()

_SHA = re.compile(r"[0-9a-f]{64}")

_HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "X-Content-Type-Options": "nosniff",
}


@router.get("/api/files/{sha}")
def get_file(sha: str) -> FileResponse:
    """No token: slides are shown in `<img>`, which cannot send a header. The 64-hex content
    hash is the capability. Only a full-match hash ever reaches the file system, so the path
    cannot be steered out of `files_dir`."""
    if _SHA.fullmatch(sha) is None:
        raise HTTPException(404, "Not found")
    mime = files.mime_of(sha)
    path = files.path_of(sha)
    if mime is None or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type=mime, headers=_HEADERS)
