from datetime import timedelta
from types import SimpleNamespace

import pytest

from app import db
from app.api import deps
from app.services import classes, sessions, students, teachers


@pytest.fixture
def roster_class():
    """A class with three students; `.ids` follow the roster order."""
    tid = teachers.create("owner", "pw", is_admin=False)
    cid = classes.create(tid, "3A")
    ids = [students.add(cid, n) for n in ("Aisha", "Ben", "Chen")]
    return SimpleNamespace(id=cid, code=classes.get_owned(tid, cid)["code"], ids=ids, teacher_id=tid)


def _post(client, code, sid, pin):
    return client.post("/api/signin", json={"code": code, "student_id": sid, "pin": pin})


def _pin(roster_class, i=0):
    return students.list_for(roster_class.id)[i]["pin"]


def _wrong(roster_class, i=0):
    return "0000" if _pin(roster_class, i) != "0000" else "1111"


def conn_row(sid):
    row = students.get(sid)
    return (row["failed_pins"], row["locked_until"])


def test_fifth_wrong_pin_locks_for_five_minutes(client, roster_class, clock_at):
    code, sid = roster_class.code, roster_class.ids[0]
    db.set_clock(lambda: clock_at(timedelta(0)))
    for left in (4, 3, 2, 1):
        r = client.post("/api/signin", json={"code": code, "student_id": sid, "pin": "0000x"})
        assert r.status_code == 401 and r.json()["tries_left"] == left
        assert r.json()["detail"] == "That PIN isn't right"
    r = client.post("/api/signin", json={"code": code, "student_id": sid, "pin": "0000x"})
    assert r.status_code == 423
    assert r.json()["detail"] == "Too many tries. Ask your teacher to unlock you, or wait 5 minutes."
    assert r.json()["until"]
    right = students.list_for(roster_class.id)[0]["pin"]
    assert client.post("/api/signin", json={"code": code, "student_id": sid, "pin": right}).status_code == 423
    db.set_clock(lambda: clock_at(timedelta(minutes=5, seconds=1)))
    assert client.post("/api/signin", json={"code": code, "student_id": sid, "pin": right}).status_code == 200


def test_locked_student_wrong_pin_adds_no_failure_and_expiry_gives_fresh_tries(
    client, roster_class, clock_at
):
    code, sid = roster_class.code, roster_class.ids[0]
    db.set_clock(lambda: clock_at(timedelta(0)))
    for _ in range(5):
        _post(client, code, sid, _wrong(roster_class))
    assert _post(client, code, sid, _wrong(roster_class)).status_code == 423
    locked = conn_row(sid)
    # still locked, a wrong PIN: no extra failure, and the lock is not extended
    r = _post(client, code, sid, _wrong(roster_class))
    assert r.status_code == 423
    assert conn_row(sid) == locked == (5, r.json()["until"])
    db.set_clock(lambda: clock_at(timedelta(minutes=6)))
    r = _post(client, code, sid, _wrong(roster_class))
    assert r.status_code == 401 and r.json()["tries_left"] == 4  # a fresh five, not stuck at 5


def test_right_pin_resets_the_count(client, roster_class):
    code, sid = roster_class.code, roster_class.ids[0]
    for _ in range(3):
        assert _post(client, code, sid, _wrong(roster_class)).status_code == 401
    assert _post(client, code, sid, _pin(roster_class)).status_code == 200
    r = _post(client, code, sid, _wrong(roster_class))
    assert r.status_code == 401 and r.json()["tries_left"] == 4


def test_sign_in_returns_token_student_and_class_name(client, roster_class):
    code, sid = roster_class.code, roster_class.ids[1]
    r = _post(client, code, sid, _pin(roster_class, 1))
    assert r.status_code == 200
    body = r.json()
    assert body["student"] == {"id": sid, "name": "Ben"} and body["class_name"] == "3A"
    assert sessions.resolve(body["token"], "student") == sid


def test_teacher_unlock_clears_lock(client, roster_class):
    from fastapi.testclient import TestClient

    from app.main import app

    code, sid = roster_class.code, roster_class.ids[0]
    for _ in range(5):
        _post(client, code, sid, _wrong(roster_class))
    assert _post(client, code, sid, _pin(roster_class)).status_code == 423
    owner = TestClient(app)
    token = owner.post("/api/teacher/login", json={"username": "owner", "password": "pw"}).json()["token"]
    owner.headers["Authorization"] = f"Bearer {token}"
    r = owner.post(f"/api/teacher/classes/{roster_class.id}/students/{sid}/unlock")
    assert r.status_code == 204
    assert _post(client, code, sid, _pin(roster_class)).status_code == 200


def test_code_is_normalised(client, roster_class):
    messy = f" {roster_class.code[:2].lower()}-{roster_class.code[2]} {roster_class.code[3:]} "
    r = client.post("/api/signin/class", json={"code": messy})
    assert r.status_code == 200
    assert r.json()["class_name"] == "3A"
    assert [s["name"] for s in r.json()["students"]] == ["Aisha", "Ben", "Chen"]
    assert set(r.json()["students"][0]) == {"id", "name"}  # never the PIN
    assert _post(client, messy, roster_class.ids[0], _pin(roster_class)).status_code == 200


def test_unknown_code_is_404(client):
    r = client.post("/api/signin/class", json={"code": "ZZZZZZ"})
    assert r.status_code == 404 and r.json()["detail"] == "No class has that code"
    assert _post(client, "ZZZZZZ", 1, "1234").status_code == 404


def test_student_of_other_class_is_404(client, roster_class):
    other = classes.create(roster_class.teacher_id, "3B")
    outsider = students.add(other, "Dana")
    r = _post(client, roster_class.code, outsider, students.list_for(other)[0]["pin"])
    assert r.status_code == 404 and r.json()["detail"] == "That name isn't in this class"
    assert _post(client, roster_class.code, 99999, "1234").status_code == 404


def test_malformed_pin_is_a_wrong_pin(client, roster_class):
    for bad in ("12", "", "12345", "abcd"):
        assert _post(client, roster_class.code, roster_class.ids[2], bad).status_code == 401


def test_student_token_is_not_a_teacher_token(client, roster_class):
    token = _post(client, roster_class.code, roster_class.ids[0], _pin(roster_class)).json()["token"]
    r = client.get("/api/teacher/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_get_student_resolves_and_a_deleted_student_is_401(roster_class):
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    sid = roster_class.ids[0]
    token = sessions.issue("student", sid)
    cred = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    me = deps.get_student(cred)
    assert (me.id, me.class_id, me.name) == (sid, roster_class.id, "Aisha")
    students.remove(roster_class.id, sid)
    with pytest.raises(HTTPException) as e:
        deps.get_student(cred)
    assert e.value.status_code == 401
    with pytest.raises(HTTPException) as e:
        deps.get_student(None)
    assert e.value.status_code == 401
    # a teacher token is no student token
    ttok = sessions.issue("teacher", sid)
    with pytest.raises(HTTPException):
        deps.get_student(HTTPAuthorizationCredentials(scheme="Bearer", credentials=ttok))
