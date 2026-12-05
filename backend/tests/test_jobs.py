import pytest

from app import db
from app.core.errors import UserFacingError
from app.services import jobs
from fakes import InlineExecutor, NeverRunsExecutor


def _row(conn, job_id):
    return conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


def test_job_runs_to_done(conn):
    seen = []
    job_id = jobs.start("deck", 7, lambda jid: seen.append(jid))
    assert seen == [job_id]
    assert jobs.status(job_id) == {
        "id": job_id, "kind": "deck", "subject_id": 7, "status": "done", "error": None,
    }
    row = _row(conn, job_id)
    assert row["started_at"] and row["finished_at"]


def test_unknown_kind_and_unknown_job():
    with pytest.raises(ValueError):
        jobs.start("hmw", 1, lambda jid: None)
    with pytest.raises(LookupError):
        jobs.status(999)


def test_busy_when_queued():
    jobs.set_executor(NeverRunsExecutor())
    first = jobs.start("deck", 1, lambda jid: None)
    assert jobs.status(first)["status"] == "queued"
    with pytest.raises(jobs.Busy):
        jobs.start("deck", 1, lambda jid: None)
    jobs.start("deck", 2, lambda jid: None)  # another subject is fine


def test_busy_when_running():
    seen = {}

    def work(jid):
        assert jobs.status(jid)["status"] == "running"
        with pytest.raises(jobs.Busy):
            jobs.start("deck", 3, lambda j: None)
        seen["ok"] = True

    jobs.start("deck", 3, work)
    assert seen == {"ok": True}
    jobs.start("deck", 3, lambda jid: None)  # done jobs do not block


def test_orphans_fail_on_start(conn):
    jobs.set_executor(NeverRunsExecutor())
    queued = jobs.start("deck", 1, lambda jid: None)
    running = jobs.start("deck", 2, lambda jid: None)
    conn.execute("UPDATE jobs SET status='running' WHERE id = ?", (running,))
    jobs.set_executor(InlineExecutor())
    done = jobs.start("deck", 4, lambda jid: None)

    assert jobs.fail_orphans() == 2
    for jid in (queued, running):
        s = jobs.status(jid)
        assert s["status"] == "failed"
        assert s["error"] == "The server restarted during the conversion"
        assert _row(conn, jid)["finished_at"]
    assert jobs.status(done)["status"] == "done"
    assert jobs.fail_orphans() == 0
    jobs.start("deck", 1, lambda jid: None)  # no longer busy


def test_work_exception_marks_failed_with_message():
    def boom(jid):
        raise UserFacingError("This deck has too many slides")

    job_id = jobs.start("deck", 1, boom)
    s = jobs.status(job_id)
    assert s["status"] == "failed"
    assert s["error"] == "This deck has too many slides"


def test_other_exception_is_generic_and_logged(caplog):
    def boom(jid):
        raise RuntimeError("secret internals /tmp/x")

    with caplog.at_level("ERROR"):
        job_id = jobs.start("deck", 1, boom)
    s = jobs.status(job_id)
    assert s["status"] == "failed"
    assert s["error"] == "The conversion failed unexpectedly"
    assert "secret internals" in caplog.text


def test_work_runs_outside_a_transaction():
    def work(jid):
        # the write lock is not held while work runs: another thread can write
        import threading
        out = []

        def other():
            with db.transaction() as c:
                c.execute("SELECT 1")
            out.append(True)

        t = threading.Thread(target=other)
        t.start()
        t.join(5)
        assert out == [True]

    assert jobs.status(jobs.start("deck", 1, work))["status"] == "done"
