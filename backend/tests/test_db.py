import sqlite3
from pathlib import Path

import pytest

from app import db
from app.config import settings


def test_migrate_applies_every_file_once(conn):
    first = db.migrate(conn)
    second = db.migrate(conn)
    assert first == second == len(list(db.MIGRATIONS_DIR.glob("*.sql")))
    names = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"teachers", "sessions", "schema_migrations"} <= names


def test_connection_pragmas(conn):
    assert conn.execute("pragma journal_mode").fetchone()[0] == "wal"
    assert conn.execute("pragma foreign_keys").fetchone()[0] == 1


def test_clock_is_overridable():
    db.set_clock(lambda: "2026-10-30T01:02:03Z")
    try:
        assert db.now() == "2026-10-30T01:02:03Z"
    finally:
        db.set_clock(None)
    assert db.now().endswith("Z") and db.now() != "2026-10-30T01:02:03Z"


def test_token_hash_lookups_are_indexed(conn):
    plan = conn.execute("explain query plan select * from sessions where token_hash = 'h'").fetchall()
    assert any("USING INDEX" in row["detail"] or "USING COVERING INDEX" in row["detail"] for row in plan)


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("interactive_events", "step_id"),
        ("interactive_events", "student_id"),
        ("step_states", "step_id"),
        ("step_states", "student_id"),
        ("blank_answers", "student_id"),
    ],
)
def test_work_is_found_by_step_and_by_student_through_an_index(conn, table, column):
    """Removing a step or a student (and its foreign-key checks and cascades), and a lesson
    edit's look for students' work, find the rows by an index, never a scan of every event."""
    plan = conn.execute(f"explain query plan select 1 from {table} where {column} = 1").fetchall()
    details = " | ".join(row["detail"] for row in plan)
    assert "SEARCH" in details and "INDEX" in details and "SCAN" not in details, details


def test_username_and_token_hash_are_unique(conn):
    conn.execute("insert into teachers (username, password_hash, created_at) values ('a', 'h', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("insert into teachers (username, password_hash, created_at) values ('a', 'h2', 't')")
    conn.execute("insert into sessions (token_hash, scope, subject_id, expires_at, created_at) "
                 "values ('h', 'student', 1, 't', 't')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("insert into sessions (token_hash, scope, subject_id, expires_at, created_at) "
                     "values ('h', 'teacher', 1, 't', 't')")


def test_enum_columns_reject_unknown_values(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("insert into sessions (token_hash, scope, subject_id, expires_at, created_at) "
                     "values ('h2', 'admin', 1, 't', 't')")


def test_teacher_defaults_to_not_admin(conn):
    conn.execute("insert into teachers (username, password_hash, created_at) values ('a', 'h', 't')")
    assert conn.execute("select is_admin from teachers").fetchone()[0] == 0


def test_a_failing_migration_leaves_no_trace(conn, tmp_path, monkeypatch):
    bad = tmp_path / "migs"
    bad.mkdir()
    (bad / "0099_bad.sql").write_text("create table half (x); select * from nonexistent;")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", bad)
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(conn)
    names = {r[0] for r in conn.execute("select name from sqlite_master")}
    assert "half" not in names
    # still at the last real migration; 0099 was not recorded
    assert db.schema_version(conn) == len(list(Path(__file__).parent.parent.joinpath("app", "migrations").glob("*.sql")))


def test_transaction_commits_on_success_and_rolls_back_on_error(conn):
    with db.transaction() as tx:
        assert tx.in_transaction
        tx.execute("insert into teachers (username, password_hash, created_at) values ('kept', 'h', 't')")
    with pytest.raises(RuntimeError):
        with db.transaction() as tx:
            tx.execute("insert into teachers (username, password_hash, created_at) values ('lost', 'h', 't')")
            raise RuntimeError("boom")
    titles = [r[0] for r in conn.execute("select username from teachers")]
    assert titles == ["kept"]


class _SpyLock:
    """Stands in for `db._write_lock`: logs acquire and release into the same list the SQL goes to."""

    def __init__(self, log):
        self.log = log

    def __enter__(self):
        self.log.append("LOCK acquire")
        return self

    def __exit__(self, *exc):
        self.log.append("LOCK release")


class _SpyConn:
    """The real connection, with `close` logged into the same list (a sqlite3.Connection's own
    attributes cannot be replaced)."""

    def __init__(self, conn, log):
        self._conn = conn
        self._log = log

    def close(self):
        self._log.append("close")
        self._conn.close()

    def __getattr__(self, name):
        return getattr(self._conn, name)


def _spy(monkeypatch):
    """Logs, in order: the lock's acquire and release, `connect` and `close`, and every SQL
    statement but the PRAGMAs `connect` runs. The lock must span connect..close (ruling 19:
    narrowing it to BEGIN..COMMIT measurably brought the stalls back)."""

    log: list[str] = []
    real = db.connect

    def spying_connect():
        log.append("connect")
        c = real()
        c.set_trace_callback(lambda sql: log.append(sql) if not sql.startswith("PRAGMA") else None)
        return _SpyConn(c, log)

    monkeypatch.setattr(db, "connect", spying_connect)
    monkeypatch.setattr(db, "_write_lock", _SpyLock(log))
    return log


def test_a_write_transaction_holds_the_in_process_lock_from_connect_to_close(conn, monkeypatch):
    """Under a build storm ~60 threads fight for SQLite's one writer lock, and SQLite's own busy
    handler makes them sleep and retry (1, 2, 5 ... 100 ms), so a waiter wakes long after the
    lock is free and every request queued behind the writers stalls. One process means one lock
    in Python wakes the next writer the moment the last commits (plan 3's measurements)."""

    log = _spy(monkeypatch)
    with db.transaction() as tx:
        tx.execute("insert into teachers (username, password_hash, created_at) values ('w', 'h', 't')")
    assert log == [
        "LOCK acquire",
        "connect",  # opening runs PRAGMAs that need the file's locks
        "BEGIN IMMEDIATE",
        "insert into teachers (username, password_hash, created_at) values ('w', 'h', 't')",
        "COMMIT",
        "close",  # close() can checkpoint the WAL
        "LOCK release",
    ]


def test_the_lock_is_released_after_a_rollback(conn, monkeypatch):

    log = _spy(monkeypatch)
    with pytest.raises(RuntimeError):
        with db.transaction() as tx:
            tx.execute("insert into teachers (username, password_hash, created_at) values ('lost', 'h', 't')")
            raise RuntimeError("boom")
    assert log[:2] == ["LOCK acquire", "connect"] and log[-3:] == ["ROLLBACK", "close", "LOCK release"]
    assert "COMMIT" not in log


def test_concurrent_writers_all_commit_without_sqlite_ever_reporting_busy(conn, monkeypatch):
    """With SQLite's busy timeout at zero, a writer that reached BEGIN IMMEDIATE while another
    held the file lock would fail at once with "database is locked". All of them commit only
    because the in-process lock queues them first."""
    import threading
    import time


    def no_wait_connect():
        c = sqlite3.connect(settings.database_path, timeout=0, check_same_thread=False,
                            isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        return c

    monkeypatch.setattr(db, "connect", no_wait_connect)
    n = 8
    errors: list[BaseException] = []
    start = threading.Barrier(n)

    def write(i):
        try:
            start.wait(timeout=10)
            with db.transaction() as tx:
                time.sleep(0.01)   # holds the lock long enough that the others arrive meanwhile
                tx.execute("insert into teachers (username, password_hash, created_at) values (?, 'h', 't')", (f"w{i}",))
        except BaseException as e:   # noqa: BLE001 - the test reports whatever a thread raised
            errors.append(e)

    threads = [threading.Thread(target=write, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []
    titles = {r[0] for r in conn.execute("select username from teachers")}
    assert titles == {f"w{i}" for i in range(n)}


def test_the_lock_is_released_when_begin_itself_fails(conn, monkeypatch):
    import threading


    class Refusing:
        def __init__(self, real):
            self.real = real

        def execute(self, sql, *a):
            if sql == "BEGIN IMMEDIATE":
                raise sqlite3.OperationalError("database is locked")
            return self.real.execute(sql, *a)

        def close(self):
            self.real.close()

    real_connect = db.connect
    monkeypatch.setattr(db, "connect", lambda: Refusing(real_connect()))
    with pytest.raises(sqlite3.OperationalError):
        with db.transaction():
            pass
    got = []   # the lock is re-entrant, so ask from another thread whether it is free again

    def ask():
        got.append(db._write_lock.acquire(blocking=False))
        if got[-1]:
            db._write_lock.release()

    t = threading.Thread(target=ask)
    t.start()
    t.join(timeout=10)
    assert got == [True]


_PARENT_CHILD = (
    "CREATE TABLE parent (id INTEGER PRIMARY KEY, label TEXT NOT NULL);\n"
    "CREATE TABLE child (id INTEGER PRIMARY KEY,"
    " parent_id INTEGER NOT NULL REFERENCES parent(id) ON DELETE CASCADE);\n"
)
_REBUILD_PARENT = (
    "CREATE TABLE parent_new (id INTEGER PRIMARY KEY, label TEXT NOT NULL, extra TEXT NOT NULL DEFAULT '');\n"
    "INSERT INTO parent_new (id, label) SELECT id, label FROM parent;\n"
    "DROP TABLE parent;\n"
    "ALTER TABLE parent_new RENAME TO parent;\n"
)


def _own_migrations(tmp_path, monkeypatch, files: dict[str, str]):
    """A fresh database file and a migrations folder holding exactly `files`, applied to 0001
    with one parent and one child row seeded. Returns the connection."""
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "own.sqlite"))
    migs = tmp_path / "own"
    migs.mkdir()
    (migs / "0001_tables.sql").write_text(_PARENT_CHILD)
    monkeypatch.setattr(db, "MIGRATIONS_DIR", migs)
    c = db.connect()
    assert db.migrate(c) == 1
    c.execute("INSERT INTO parent (id, label) VALUES (1, 'p')")
    c.execute("INSERT INTO child (id, parent_id) VALUES (1, 1)")
    for name, sql in files.items():
        (migs / name).write_text(sql)
    return c


def test_a_rebuild_without_the_marker_cascades_through_the_dropped_table(tmp_path, monkeypatch):
    """Why the marker exists: under foreign_keys=ON, DROP TABLE deletes its rows first, and the
    delete cascades into every child."""
    c = _own_migrations(tmp_path, monkeypatch, {"0002_rebuild.sql": _REBUILD_PARENT})
    try:
        assert db.migrate(c) == 2
        assert c.execute("SELECT COUNT(*) FROM child").fetchone()[0] == 0
    finally:
        c.close()


def test_the_foreign_keys_off_marker_keeps_the_children_of_a_rebuilt_table(tmp_path, monkeypatch):
    c = _own_migrations(
        tmp_path, monkeypatch,
        {"0002_rebuild.sql": "-- pragma: foreign_keys=off\n" + _REBUILD_PARENT},
    )
    try:
        assert db.migrate(c) == 2
        assert [tuple(r) for r in c.execute("SELECT id, parent_id FROM child")] == [(1, 1)]
        assert [tuple(r) for r in c.execute("SELECT id, label, extra FROM parent")] == [(1, "p", "")]
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1  # on again afterwards
        c.execute("DELETE FROM parent")  # the rebuilt parent still cascades
        assert c.execute("SELECT COUNT(*) FROM child").fetchone()[0] == 0
    finally:
        c.close()


def test_the_marker_only_counts_on_the_first_line(tmp_path, monkeypatch):
    c = _own_migrations(
        tmp_path, monkeypatch,
        {"0002_rebuild.sql": "-- a comment first\n-- pragma: foreign_keys=off\n" + _REBUILD_PARENT},
    )
    try:
        assert db.migrate(c) == 2
        assert c.execute("SELECT COUNT(*) FROM child").fetchone()[0] == 0  # it cascaded
    finally:
        c.close()


def test_a_marked_file_that_leaves_a_dangling_key_is_rolled_back(tmp_path, monkeypatch):
    c = _own_migrations(
        tmp_path, monkeypatch,
        {"0002_dangling.sql": "-- pragma: foreign_keys=off\nCREATE TABLE half (x);\nDELETE FROM parent;\n"},
    )
    try:
        with pytest.raises(RuntimeError, match="foreign key") as e:
            db.migrate(c)
        assert "child" in str(e.value)  # the violation is named
        assert db.schema_version(c) == 1
        assert c.execute("SELECT COUNT(*) FROM parent").fetchone()[0] == 1  # the delete rolled back
        assert c.execute("SELECT 1 FROM sqlite_master WHERE name = 'half'").fetchone() is None
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1  # on again after the failure
    finally:
        c.close()


def test_a_marked_file_that_fails_turns_foreign_keys_back_on(tmp_path, monkeypatch):
    c = _own_migrations(
        tmp_path, monkeypatch,
        {"0002_bad.sql": "-- pragma: foreign_keys=off\nSELECT * FROM nonexistent;\n"},
    )
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.migrate(c)
        assert db.schema_version(c) == 1
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        c.close()


def test_a_marked_file_refuses_to_run_inside_an_open_transaction(tmp_path, monkeypatch):
    """SQLite ignores `PRAGMA foreign_keys` inside a transaction, so the rebuild would run with
    keys on and cascade; migrate refuses instead of running it that way."""
    c = _own_migrations(
        tmp_path, monkeypatch,
        {"0002_rebuild.sql": "-- pragma: foreign_keys=off\n" + _REBUILD_PARENT},
    )
    try:
        c.execute("BEGIN")
        with pytest.raises(RuntimeError, match="transaction"):
            db.migrate(c)
        c.execute("ROLLBACK")
        assert db.schema_version(c) == 1
        assert c.execute("SELECT COUNT(*) FROM child").fetchone()[0] == 1  # nothing cascaded
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        c.close()
