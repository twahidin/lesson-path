"""Background jobs (slide conversion): a row in `jobs`, a pool thread, a status to poll.

`start` inserts the row `queued` and submits `_run` to a pool of
`settings.convert_max_concurrent` threads. `_run` marks the row `running` in a short
transaction, calls `work(job_id)` with no transaction open, and marks it `done`, or `failed`
when `work` raises. A `UserFacingError` (Task 7's `ConvertError` subclasses it) stores its
message; any other exception logs its traceback and stores a generic message.

Per-process state (the executor): one worker, one replica.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Executor, ThreadPoolExecutor
from typing import Any, Literal

from app import db
from app.config import settings
from app.core.errors import UserFacingError

log = logging.getLogger(__name__)

KINDS = ("deck",)

UNEXPECTED = "The conversion failed unexpectedly"
RESTARTED = "The server restarted during the conversion"


class Busy(Exception):
    """A job of this kind for this subject is already queued or running."""


_lock = threading.Lock()
_executor: Executor | None = None


def set_executor(ex: Executor | None) -> None:
    """Install `ex` (the tests' inline executor); None forgets it, so the real pool is rebuilt
    lazily from settings."""
    global _executor
    with _lock:
        _executor = ex


def _get_executor() -> Executor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=settings.convert_max_concurrent)
        return _executor


def start(kind: Literal["deck"], subject_id: int, work: Callable[[int], None]) -> int:
    """Queue `work` and return the job id. `ValueError` for an unknown kind; `Busy` when a job of
    this kind and subject is queued or running."""
    if kind not in KINDS:
        raise ValueError(f"unknown job kind {kind!r}")
    with db.transaction() as conn:
        busy = conn.execute(
            "SELECT 1 FROM jobs WHERE kind = ? AND subject_id = ? "
            "AND status IN ('queued', 'running')",
            (kind, subject_id),
        ).fetchone()
        if busy is not None:
            raise Busy(kind)
        cur = conn.execute(
            "INSERT INTO jobs (kind, subject_id, status, created_at) VALUES (?, ?, 'queued', ?)",
            (kind, subject_id, db.now()),
        )
        job_id = int(cur.lastrowid)  # type: ignore[arg-type]
    _get_executor().submit(_run, job_id, work)
    return job_id


def _run(job_id: int, work: Callable[[int], None]) -> None:
    """Runs on a pool thread and never raises: every failure is stored on the job."""
    try:
        with db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'running', started_at = ? WHERE id = ?",
                (db.now(), job_id),
            )
        work(job_id)  # no transaction is open: this is the slow part
        _settle(job_id, "done", None)
    except UserFacingError as e:
        log.warning("job %s failed: %s", job_id, e.message)
        _settle(job_id, "failed", e.message)
    except Exception:  # noqa: BLE001 - a job's failure is data, not a crash
        log.exception("job %s failed unexpectedly", job_id)
        _settle(job_id, "failed", UNEXPECTED)


def _settle(job_id: int, status: str, error: str | None) -> None:
    """Record the outcome unless `work` already settled the job itself. If even this write
    fails the row stays `running` until the next start-up's `fail_orphans`."""
    try:
        with db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, error = ?, finished_at = ? "
                "WHERE id = ? AND status IN ('queued', 'running')",
                (status, error, db.now(), job_id),
            )
    except Exception:  # noqa: BLE001
        log.exception("job %s could not be marked %s", job_id, status)


def fail_orphans() -> int:
    """Start-up sweep: no pool thread survives a restart, so every queued or running row is
    dead. Mark them failed and return how many."""
    with db.transaction() as conn:
        cur = conn.execute(
            "UPDATE jobs SET status = 'failed', error = ?, finished_at = ? "
            "WHERE status IN ('queued', 'running')",
            (RESTARTED, db.now()),
        )
        return cur.rowcount


def status(job_id: int) -> dict[str, Any]:
    """`{id, kind, subject_id, status, error}`; `LookupError` for an unknown id."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, kind, subject_id, status, error FROM jobs WHERE id = ?", (job_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise LookupError(f"job {job_id} does not exist")
    return dict(row)
