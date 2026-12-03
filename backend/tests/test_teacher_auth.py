from datetime import timedelta

import pytest

from app import db
from app.services import teachers, sessions


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_issues_a_token_that_opens_teacher_routes(client):
    teachers.create("root", "pw")
    r = client.post("/api/teacher/login", json={"username": "root", "password": "pw"})
    assert r.status_code == 200
    token = r.json()["token"]
    assert sessions.resolve(token, "teacher") is not None
    assert sessions.resolve(token, "student") is None
    me = client.get("/api/teacher/me", headers=_bearer(token))
    assert me.status_code == 200
    assert me.json()["username"] == "root"
    assert client.get("/api/teacher/me").status_code == 401


def test_me_rejects_garbage_and_wrong_scope_tokens(client):
    fid = teachers.create("root", "pw")
    assert client.get("/api/teacher/me", headers=_bearer("nope")).status_code == 401
    # A student-scope session with the same subject id must not open teacher routes.
    stoken = sessions.issue("student", fid)
    assert client.get("/api/teacher/me", headers=_bearer(stoken)).status_code == 401


def test_bad_password_and_unknown_user_are_401(client):
    teachers.create("root", "pw")
    assert client.post("/api/teacher/login", json={"username": "root", "password": "no"}).status_code == 401
    assert client.post("/api/teacher/login", json={"username": "ghost", "password": "pw"}).status_code == 401


def test_expired_session_is_rejected(clock_at):
    fid = teachers.create("root", "pw")
    token = sessions.issue("teacher", fid)
    assert sessions.resolve(token, "teacher") == fid  # valid before the clock moves
    later = clock_at(timedelta(days=1))                 # past the 12 h teacher ttl
    db.set_clock(lambda: later)
    try:
        assert sessions.resolve(token, "teacher") is None
    finally:
        db.set_clock(None)


def test_both_session_scopes_last_twelve_hours(conn):
    db.set_clock(lambda: "2030-01-01T00:00:00.000Z")
    fid = teachers.create("root", "pw")
    ttoken = sessions.issue("teacher", fid)
    stoken = sessions.issue("student", 7)
    rows = {
        r["scope"]: r["expires_at"]
        for r in conn.execute("SELECT scope, expires_at FROM sessions")
    }
    assert rows["teacher"] == "2030-01-01T12:00:00.000Z"
    assert rows["student"] == "2030-01-01T12:00:00.000Z"
    # Just inside and just outside the window.
    db.set_clock(lambda: "2030-01-01T11:59:59.000Z")
    assert sessions.resolve(ttoken, "teacher") == fid
    assert sessions.resolve(stoken, "student") == 7
    db.set_clock(lambda: "2030-01-01T12:00:00.000Z")
    assert sessions.resolve(ttoken, "teacher") is None
    assert sessions.resolve(stoken, "student") is None


def test_revoke_subject_only_removes_that_subjects_sessions_in_that_scope():
    a = sessions.issue("student", 1)
    b = sessions.issue("student", 2)
    f = sessions.issue("teacher", 1)
    sessions.revoke_subject("student", 1)
    assert sessions.resolve(a, "student") is None
    assert sessions.resolve(b, "student") == 2
    assert sessions.resolve(f, "teacher") == 1


def test_only_the_hash_of_a_token_is_stored(conn):
    token = sessions.issue("teacher", 1)
    stored = [r["token_hash"] for r in conn.execute("SELECT token_hash FROM sessions")]
    assert stored and token not in stored


def test_cli_creates_an_account(capsys):
    from app.cli import main

    assert main(["create-teacher", "root", "--password", "pw"]) == 0
    assert teachers.authenticate("root", "pw") is not None
    assert "root" in capsys.readouterr().out


def test_cli_creates_a_plain_account_unless_admin_is_asked_for(capsys):
    from app.cli import main

    assert main(["create-teacher", "helper", "--password", "pw"]) == 0
    assert main(["create-teacher", "boss", "--password", "pw", "--admin"]) == 0
    assert teachers.get(teachers.authenticate("helper", "pw"))["is_admin"] is False
    assert teachers.get(teachers.authenticate("boss", "pw"))["is_admin"] is True
    assert "admin 'boss'" in capsys.readouterr().out


def test_cli_reports_a_duplicate_and_exits_nonzero(capsys):
    from app.cli import main

    teachers.create("root", "pw")
    assert main(["create-teacher", "root", "--password", "other"]) == 1
    assert capsys.readouterr().err != ""


def test_cli_prompts_with_getpass_when_no_password_flag(monkeypatch):
    from app import cli

    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": "typed-pw")
    assert cli.main(["create-teacher", "root"]) == 0
    assert teachers.authenticate("root", "typed-pw") is not None


def test_duplicate_username_is_rejected():
    teachers.create("root", "pw")
    with pytest.raises(ValueError):
        teachers.create("root", "pw2")


@pytest.mark.parametrize("bad", ["", "x" * 73, "é" * 37])  # 37 * 2 bytes = 74
def test_create_rejects_empty_or_over_72_byte_passwords(bad):
    with pytest.raises(ValueError):
        teachers.create("root", bad)
    conn = db.connect()
    try:
        rows = conn.execute("SELECT COUNT(*) AS n FROM teachers").fetchone()["n"]
    finally:
        conn.close()
    assert rows == 0  # nothing was created: a rejected create must not leave a row behind


def test_72_byte_password_is_accepted():
    teachers.create("root", "x" * 72)
    assert teachers.authenticate("root", "x" * 72) is not None


@pytest.mark.parametrize("bad", ["", "x" * 73])
def test_login_with_unusable_password_is_401_not_500(client, bad):
    teachers.create("root", "pw")
    assert teachers.authenticate("root", bad) is None
    r = client.post("/api/teacher/login", json={"username": "root", "password": bad})
    assert r.status_code == 401


def test_teacher_client_fixture_is_logged_in(teacher_client):
    r = teacher_client.get("/api/teacher/me")
    assert r.status_code == 200
    assert r.json()["username"] == "root"


def test_get_teacher_returns_the_id_or_raises_401():
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials

    from app.api.deps import get_teacher

    def creds(t):
        return HTTPAuthorizationCredentials(scheme="Bearer", credentials=t)

    fid = teachers.create("root", "pw")
    assert get_teacher(creds(sessions.issue("teacher", fid))) == fid
    for bad in (None, creds("nope"), creds(sessions.issue("student", fid))):
        with pytest.raises(HTTPException) as exc:
            get_teacher(bad)
        assert exc.value.status_code == 401
