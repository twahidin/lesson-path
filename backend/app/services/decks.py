"""A lesson's PowerPoint deck: store the original, convert it in a background job, keep the
slide images. The `decks` row is what the teacher's page reads."""

import logging
import shutil
import tempfile
from pathlib import Path
from typing import Any

from app import db
from app.core.errors import Blocked, UserFacingError
from app.services import convert, files, jobs, lessons

log = logging.getLogger(__name__)

PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
STILL_CONVERTING = "The slides are still converting. Try again in a moment."
UNEXPECTED = "The conversion failed unexpectedly"


def begin(teacher_id: int, lesson_id: int, source: Path) -> int:
    """Store `source` as the lesson's deck and queue its conversion; returns the job id.
    `LookupError` for a lesson that is not the teacher's; `Blocked` while a conversion runs.
    A ready deck keeps its slides until the new ones land."""
    lessons.get_owned(teacher_id, lesson_id)
    sha = files.put(Path(source).read_bytes(), PPTX_MIME)  # disk work, outside any transaction
    with db.transaction() as conn:
        prev = conn.execute(
            "SELECT id, source_sha, status, error FROM decks WHERE lesson_id = ?", (lesson_id,)
        ).fetchone()
        if prev is None:
            cur = conn.execute(
                "INSERT INTO decks (lesson_id, source_sha, status, created_at)"
                " VALUES (?, ?, 'converting', ?)",
                (lesson_id, sha, db.now()),
            )
            deck_id = int(cur.lastrowid)  # type: ignore[arg-type]
        else:
            if prev["status"] == "converting":
                raise Blocked(STILL_CONVERTING)
            deck_id = int(prev["id"])
            conn.execute(
                "UPDATE decks SET source_sha = ?, status = 'converting', error = NULL"
                " WHERE id = ?",
                (sha, deck_id),
            )
    try:
        return jobs.start("deck", deck_id, lambda _job_id: _convert(deck_id, sha))
    except jobs.Busy:
        # a job is still finishing although the deck was settled: put the row back as it was
        if prev is not None:
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE decks SET source_sha = ?, status = ?, error = ? WHERE id = ?",
                    (prev["source_sha"], prev["status"], prev["error"], deck_id),
                )
        raise Blocked(STILL_CONVERTING) from None


def _fail(deck_id: int, message: str) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM slides WHERE deck_id = ?", (deck_id,))
        conn.execute(
            "UPDATE decks SET status = 'failed', error = ?, slide_count = 0 WHERE id = ?",
            (message, deck_id),
        )


def _convert(deck_id: int, sha: str) -> None:
    """The job's work. Runs with no transaction open; only the last step writes slide rows."""
    try:
        with tempfile.TemporaryDirectory(prefix="deck-") as tmp:
            src = Path(tmp) / "deck.pptx"
            shutil.copyfile(files.path_of(sha), src)
            converted = convert.current()(src, Path(tmp) / "work")
        shas = [
            (files.put(s.png, "image/png"), files.put(s.thumb, "image/png"), s.notes)
            for s in converted
        ]
        with db.transaction() as conn:
            conn.execute("DELETE FROM slides WHERE deck_id = ?", (deck_id,))
            conn.executemany(
                "INSERT INTO slides (deck_id, position, image_sha, thumb_sha, notes)"
                " VALUES (?, ?, ?, ?, ?)",
                [(deck_id, n, img, th, notes) for n, (img, th, notes) in enumerate(shas, 1)],
            )
            conn.execute(
                "UPDATE decks SET status = 'ready', error = NULL, slide_count = ? WHERE id = ?",
                (len(shas), deck_id),
            )
    except UserFacingError as e:
        _fail(deck_id, e.message)
        raise
    except Exception:
        _fail(deck_id, UNEXPECTED)
        raise


def view(lesson_id: int) -> dict[str, Any] | None:
    """`{status, error, slide_count, slides: [{position, image, thumb, notes}]}` (positions are
    1-based), or None when the lesson has no deck."""
    conn = db.connect()
    try:
        deck = conn.execute(
            "SELECT id, status, error, slide_count FROM decks WHERE lesson_id = ?", (lesson_id,)
        ).fetchone()
        if deck is None:
            return None
        rows = conn.execute(
            "SELECT position, image_sha, thumb_sha, notes FROM slides"
            " WHERE deck_id = ? ORDER BY position",
            (deck["id"],),
        ).fetchall()
    finally:
        conn.close()
    return {
        "status": deck["status"],
        "error": deck["error"],
        "slide_count": deck["slide_count"],
        "slides": [
            {
                "position": r["position"],
                "image": files.url(r["image_sha"]),
                "thumb": files.url(r["thumb_sha"]),
                "notes": r["notes"],
            }
            for r in rows
        ],
    }
