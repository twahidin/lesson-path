"""The class's countdown timer: one optional timer on the run (`runs.timer_ends_at` /
`timer_label`), set by the teacher. Stored as an absolute end instant, so every device counts to
the same moment whatever its own clock says. When it ends nothing locks: it is a cue only.
Every write bumps the run's revision once, in the same transaction."""

from datetime import datetime, timedelta

from app import db
from app.services import runs

MIN_SECONDS = 10
MAX_SECONDS = 7200
DEFAULT_LABEL = "Timer"


def _check(seconds: int) -> None:
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise ValueError(f"seconds must be {MIN_SECONDS} to {MAX_SECONDS}")


def _plus(ts: str, seconds: int) -> str:
    """`ts` plus `seconds`, in the same shape `db.now()` writes: milliseconds when the source
    has them (the real clock), whole seconds when it does not (a pinned clock)."""
    moved = datetime.fromisoformat(ts) + timedelta(seconds=seconds)
    precision = "milliseconds" if "." in ts else "seconds"
    return moved.isoformat(timespec=precision).replace("+00:00", "Z")


def ended(ends_at: str | None) -> bool:
    """True when `ends_at` is set and already past, compared as instants, not strings."""
    return ends_at is not None and datetime.fromisoformat(ends_at) < datetime.fromisoformat(db.now())


def set_for_run(run_id: int, seconds: int) -> str:
    """Start (or replace) the run's timer and return its end instant. ValueError when `seconds`
    is out of range; LookupError for an unknown run; Blocked for an ended one."""
    _check(seconds)
    ends = _plus(db.now(), seconds)
    with db.transaction() as conn:
        runs.live_row(conn, run_id)
        runs.bump(conn, run_id)
        conn.execute(
            "UPDATE runs SET timer_ends_at = ?, timer_label = ? WHERE id = ?",
            (ends, DEFAULT_LABEL, run_id),
        )
    return ends


def extend(run_id: int, seconds: int) -> str:
    """Add `seconds` to the running timer and return its end; with no timer, or one that has
    already ended, count from now."""
    _check(seconds)
    with db.transaction() as conn:
        current = runs.live_row(conn, run_id)["timer_ends_at"]
        runs.bump(conn, run_id)
        # a timer that already rang counts from now: adding to a past instant would leave the
        # "+2" button looking dead
        if current is None or ended(current):
            current = db.now()
        # "10 s to 2 h" bounds the time remaining, so +2 min on a full 2 h timer changes nothing
        ends = min(_plus(current, seconds), _plus(db.now(), MAX_SECONDS))
        conn.execute(
            "UPDATE runs SET timer_ends_at = ?, timer_label = ? WHERE id = ?",
            (ends, DEFAULT_LABEL, run_id),
        )
    return ends


def clear(run_id: int) -> None:
    """Remove the run's timer."""
    with db.transaction() as conn:
        runs.live_row(conn, run_id)
        runs.bump(conn, run_id)
        conn.execute(
            "UPDATE runs SET timer_ends_at = NULL, timer_label = NULL WHERE id = ?", (run_id,)
        )
