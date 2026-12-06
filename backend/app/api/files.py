import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services import files

router = APIRouter()

_SHA = re.compile(r"[0-9a-f]{64}")

_HEADERS = {
    "Cache-Control": "public, max-age=31536000, immutable",
    "X-Content-Type-Options": "nosniff",
    # the file is an image in an <img>; opened on its own it can run nothing
    "Content-Security-Policy": "default-src 'none'; sandbox",
}

# Only these types are ever served. Anything else (HTML, SVG, the uploaded .pptx) answers 404, so
# a file that was stored can never run script on the app's origin.
SERVABLE: frozenset[str] = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})


@router.get("/api/files/{sha}")
def get_file(sha: str) -> FileResponse:
    """No token: slides are shown in `<img>`, which cannot send a header. The 64-hex content
    hash is the capability. Only a full-match hash ever reaches the file system, so the path
    cannot be steered out of `files_dir`."""
    if _SHA.fullmatch(sha) is None:
        raise HTTPException(404, "Not found")
    mime = files.mime_of(sha)
    path = files.path_of(sha)
    if mime not in SERVABLE or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type=mime, headers=_HEADERS)
