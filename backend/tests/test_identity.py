"""A deleted student's token never opens anything, even when SQLite would reuse the id."""

from fastapi.testclient import TestClient

from app.main import app
from app.services import classes, sessions, students, teachers

STATE = "/api/student/state"


def _student_sessions(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM sessions WHERE scope = 'student'").fetchone()[0]


def _status(token: str) -> int:
    return TestClient(app).get(STATE, headers={"Authorization": f"Bearer {token}"}).status_code


def test_a_removed_students_token_does_not_pass_to_the_next_student(world, conn):
    students.add(world.cid, "Aisha")
    last = students.add(world.cid, "Ben")
    token = sessions.issue("student", last)
    assert _status(token) == 200
    students.remove(world.cid, last)
    newer = students.add(world.cid, "Cara")
    assert newer != last  # ids are never reused (AUTOINCREMENT)
    assert _status(token) == 401
    assert _student_sessions(conn) == 0  # the removal itself revoked it


def test_deleting_a_class_kills_its_students_tokens(world, conn):
    other = classes.create(world.tid, "3B")
    ids = [students.add(other, "Aisha"), students.add(other, "Ben")]
    tokens = [sessions.issue("student", i) for i in ids]
    assert [_status(t) for t in tokens] == [200, 200]
    classes.delete(world.tid, other)
    assert [_status(t) for t in tokens] == [401, 401]
    assert _student_sessions(conn) == 0  # revoked in the delete, not left to expire


def test_deleting_a_teacher_kills_their_students_tokens(world, conn):
    tid = teachers.create("t2", "pw")
    c1, c2 = classes.create(tid, "A"), classes.create(tid, "B")
    tokens = [sessions.issue("student", students.add(c, "Aisha")) for c in (c1, c2)]
    assert [_status(t) for t in tokens] == [200, 200]
    teachers.delete(tid)
    assert [_status(t) for t in tokens] == [401, 401]
    assert _student_sessions(conn) == 0  # revoked in the delete, not left to expire


def test_other_classes_students_keep_their_tokens(world):
    keep = sessions.issue("student", students.add(world.cid, "Aisha"))
    other = classes.create(world.tid, "3B")
    students.add(other, "Ben")
    classes.delete(world.tid, other)
    assert _status(keep) == 200
