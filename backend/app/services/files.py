"""Content-addressed file store: bytes on disk under `files_dir`, one row per distinct file.

`put` does all file I/O before and outside the short transaction that records the row, so no
disk write ever holds the process-wide write lock."""

import hashlib
import os
import tempfile
from pathlib import Path

from app import db
from app.config import settings


def path_of(sha: str) -> Path:
    """Where the bytes of `sha` live. `sha` must be a validated 64-hex hash."""
    return Path(settings.files_dir) / sha[:2] / sha


def url(sha: str) -> str:
    return f"/api/files/{sha}"


def put(data: bytes, mime: str) -> str:
    """Store `data` and return its SHA-256 hex. Idempotent: the same bytes give the same hash,
    one file and one row (the first `mime` wins). The file lands via a temp file in the same
    directory, `fsync` and `os.replace`, so a reader never sees a partial file."""
    sha = hashlib.sha256(data).hexdigest()
    dest = path_of(sha)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO files (sha, mime, size, created_at) VALUES (?, ?, ?, ?)",
            (sha, mime, len(data), db.now()),
        )
    return sha


def mime_of(sha: str) -> str | None:
    """The stored type of `sha`, or None when there is no such row."""
    conn = db.connect()
    try:
        row = conn.execute("SELECT mime FROM files WHERE sha = ?", (sha,)).fetchone()
    finally:
        conn.close()
    return None if row is None else str(row["mime"])
