"""An interactive step's file: one `.html` page the teacher uploads. It is stored as uploaded
(content-addressed, mime `text/html`) and served only by `api/interactives`, with the runtime
added and a policy that blocks the network. Storing a file changes nothing a student sees until
the lesson's steps are saved, so an upload is allowed during a live run."""

from typing import Any

from app.core.errors import UserFacingError
from app.services import files

MAX_BYTES = 5 * 1024 * 1024
NOT_UTF8 = "Save the file as UTF-8 and upload it again"

# A page may load libraries and fonts from these hosts, and nothing else; it may not fetch, open
# sockets, submit forms or frame anything.
CDNS = "https://cdnjs.cloudflare.com https://cdn.jsdelivr.net https://unpkg.com"
POLICY = (
    "sandbox allow-scripts allow-forms allow-modals; default-src 'none'; "
    f"script-src 'unsafe-inline' 'unsafe-eval' {CDNS}; "
    f"style-src 'unsafe-inline' {CDNS} https://fonts.googleapis.com; "
    f"font-src data: {CDNS} https://fonts.gstatic.com; img-src data: blob: {CDNS}; "
    "media-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none'; "
    "frame-src 'none'"
)


class NotHtml(ValueError):
    """The file name is not `.html` or `.htm` (the route answers 415)."""


class TooLarge(ValueError):
    """The file is over `MAX_BYTES` (the route answers 413)."""


def decode(data: bytes) -> str:
    """The page text. A UTF-8 byte order mark is dropped; anything not UTF-8 is a
    `UserFacingError`."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UserFacingError(NOT_UTF8) from None


def store(teacher_id: int, lesson_id: int, data: bytes, filename: str) -> dict[str, Any]:
    """Check and keep an uploaded page. The caller has already checked that the lesson is the
    teacher's."""
    if not filename.lower().endswith((".html", ".htm")):
        raise NotHtml(filename)
    if len(data) > MAX_BYTES:
        raise TooLarge(len(data))
    decode(data)
    return {"file": files.put(data, "text/html"), "name": filename, "size": len(data)}
