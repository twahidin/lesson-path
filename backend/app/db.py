"""The SQLite layer: connections, numbered migrations, transactions, the clock.

One database file holds everything. Connections are cheap, so each request and
each `transaction()` opens its own; no connection is shared between threads. What the
threads do share is the write lock below: one process, one writer at a time.
"""
import re
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_MIGRATION_FILE = re.compile(r"^(\d{4})_.+\.sql$")

_clock: Callable[[], str] | None = None


def now() -> str:
    """UTC ISO-8601 with a `Z` suffix. Every stored timestamp comes from here."""
    if _clock is not None:
        return _clock()
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def set_clock(fn: Callable[[], str] | None) -> None:
    """Tests pin the clock with a function; `None` restores the real one."""
    global _clock
    _clock = fn


def connect() -> sqlite3.Connection:
    """Open the database. Autocommit mode: transactions are explicit."""
    conn = sqlite3.connect(
        settings.database_path, check_same_thread=False, isolation_level=None
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def reading(conn: sqlite3.Connection | None = None) -> Iterator[sqlite3.Connection]:
    """A connection for reads: the caller's when given (left open), else a fresh one closed on
    exit. Lets a poll read everything on one connection."""
    if conn is not None:
        yield conn
        return
    own = connect()
    try:
        yield own
    finally:
        own.close()


# One process owns the database (one uvicorn worker, one replica), so writers are queued here,
# in Python, before they ask SQLite for its writer lock. SQLite's own busy handler makes a
# waiting writer sleep and retry (1, 2, 5 ... 100 ms): with the thread pool and 24 job threads
# all writing, waiters wake long after the lock is free, the pool fills with sleeping writers,
# and the polls queued behind them stall (a 150-build storm took the changed-poll p95 from
# ~5 ms to 130-360 ms; docs/verification/2026-10-31-plan-3-measurements.md). Reads never take
# this lock: WAL readers do not block.
#
# THE INVARIANT: nothing slow or blocking inside a `with transaction()` block. The lock is
# process-wide and has no timeout, so a render, a network or provider call, a sleep or a wait on
# a Future in one block stalls every writer in the process. Do that work outside, then write.
#
# Re-entrant, so a nested `transaction()` in one thread still fails the way it always did (the
# inner BEGIN IMMEDIATE meets the outer's SQLite lock).
_write_lock = threading.RLock()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """A write transaction: `BEGIN IMMEDIATE`, commit on success, roll back on error. The
    in-process write lock is held from before the connection opens until after it closes: the
    PRAGMAs on open and the WAL checkpoint that `close()` can run need the file's locks too, and
    doing either outside the lock measurably brought the stalls back (the narrowed variants are
    in docs/verification/2026-10-31-plan-3-measurements.md). Keep the body short: see the
    invariant above."""
    with _write_lock:
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()


# A migration file whose first line is exactly this runs with foreign keys off. A table rebuild
# (create the new shape, copy, drop the old, rename) is the only way to change a CHECK, a NOT
# NULL or a column other tables reference, and under foreign_keys=ON the DROP deletes the old
# table's rows first, cascading through every child. SQLite ignores the pragma inside a
# transaction, so it is set before BEGIN; `PRAGMA foreign_key_check` then stands in for the
# checks that were off, and a violation rolls the file back.
FOREIGN_KEYS_OFF_MARKER = "-- pragma: foreign_keys=off"


def migrate(conn: sqlite3.Connection) -> int:
    """Apply `migrations/NNNN_*.sql` in order, once each, and return the latest version.

    Each file runs in its own transaction together with the row that records it,
    so a failing file leaves the database at the previous version. A file that starts with
    `FOREIGN_KEYS_OFF_MARKER` runs with foreign keys off and must leave
    `PRAGMA foreign_key_check` empty, or it is rolled back with a RuntimeError naming the
    violations; foreign keys are on again afterwards whether or not it succeeded. A marked
    file refuses to run (RuntimeError) while the connection has a transaction open.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_migrations")}
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        m = _MIGRATION_FILE.match(path.name)
        if m is None:
            raise ValueError(f"migration file not named NNNN_name.sql: {path.name}")
        version = int(m.group(1))
        if version in applied:
            continue
        sql = path.read_text()
        keys_off = sql.split("\n", 1)[0].strip() == FOREIGN_KEYS_OFF_MARKER
        if keys_off:
            # SQLite ignores the pragma inside a transaction, which would run the rebuild with
            # keys on (and executescript would first COMMIT the caller's open transaction)
            if conn.in_transaction:
                raise RuntimeError(
                    f"migration {path.name} turns foreign keys off and cannot run inside an"
                    " open transaction"
                )
            conn.execute("PRAGMA foreign_keys=OFF")
        try:
            conn.executescript("BEGIN IMMEDIATE;\n" + sql)
            if keys_off:
                broken = [tuple(r) for r in conn.execute("PRAGMA foreign_key_check")]
                if broken:
                    raise RuntimeError(
                        f"migration {path.name} leaves foreign key violations"
                        f" (table, rowid, parent, fkid): {broken}"
                    )
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, now()),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            if keys_off:
                conn.execute("PRAGMA foreign_keys=ON")
    return schema_version(conn)


def schema_version(conn: sqlite3.Connection) -> int:
    """The latest applied migration version, 0 on an empty database."""
    row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return row[0] or 0
