import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.core.errors import UserFacingError
from app.services import files, interactives, lesson_runtime

router = APIRouter()

_SHA = re.compile(r"[0-9a-f]{64}")

_HEADERS = {
    "Cache-Control": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": interactives.POLICY,
}


@router.get("/api/interactives/{sha}")
def get_interactive(sha: str) -> Response:
    """No token: a frame cannot send a header, and the 64-hex content hash is the capability. Only
    a stored `text/html` file is served here (`/api/files` serves images only). The header's
    `sandbox` gives the page an opaque origin even when this URL is opened on its own."""
    if _SHA.fullmatch(sha) is None:
        raise HTTPException(404, "Not found")
    path = files.path_of(sha)
    if files.mime_of(sha) != "text/html" or not path.is_file():
        raise HTTPException(404, "Not found")
    try:
        html = interactives.decode(path.read_bytes())
    except UserFacingError:  # only possible if the file was changed on disk
        raise HTTPException(404, "Not found") from None
    return Response(
        lesson_runtime.inject(html), media_type="text/html; charset=utf-8", headers=_HEADERS
    )
