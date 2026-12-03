"""The admin comes from TLP_ADMIN_USERNAME / TLP_ADMIN_PASSWORD at start-up, so a fresh deploy
needs no shell step. `teachers.ensure` is the rule; the lifespan applies it with
`is_admin=True`."""

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services import teachers


def _count(conn) -> int:
    return int(conn.execute("SELECT count(*) FROM teachers").fetchone()[0])


def _row(conn, username: str):
    return conn.execute(
        "SELECT password_hash, is_admin FROM teachers WHERE username = ?", (username,)
    ).fetchone()


def _login(c: TestClient, username: str, password: str) -> int:
    return c.post("/api/teacher/login", json={"username": username, "password": password}).status_code


def test_ensure_creates_a_missing_account_with_the_flag_asked_for(conn):
    assert teachers.authenticate("seed", "pw1") is None
    assert teachers.ensure("seed", "pw1", is_admin=True) == "created"
    assert teachers.authenticate("seed", "pw1") is not None
    assert _row(conn, "seed")["is_admin"] == 1
    assert teachers.ensure("plain", "pw2") == "created"
    assert _row(conn, "plain")["is_admin"] == 0


def test_ensure_changes_the_password_of_an_existing_account():
    teachers.create("seed", "old")
    assert teachers.ensure("seed", "new") == "updated"
    assert teachers.authenticate("seed", "old") is None
    assert teachers.authenticate("seed", "new") is not None


def test_ensure_promotes_an_existing_account_without_rehashing(conn):
    teachers.create("seed", "pw1")
    before = _row(conn, "seed")["password_hash"]
    assert teachers.ensure("seed", "pw1", is_admin=True) == "updated"
    after = _row(conn, "seed")
    assert after["is_admin"] == 1
    assert after["password_hash"] == before


def test_ensure_leaves_a_matching_account_alone(conn):
    teachers.create("seed", "pw1", is_admin=True)
    before = _row(conn, "seed")["password_hash"]
    assert teachers.ensure("seed", "pw1", is_admin=True) == "unchanged"
    # bcrypt salts every hash, so a needless re-hash would change the stored value.
    assert _row(conn, "seed")["password_hash"] == before
    assert _count(conn) == 1


@pytest.mark.parametrize("username,password", [("", "pw"), ("  ", "pw"), ("seed", ""), ("seed", "x" * 73)])
def test_ensure_rejects_what_create_rejects(username, password, conn):
    with pytest.raises(ValueError):
        teachers.ensure(username, password)
    assert _count(conn) == 0


def test_get_reports_the_admin_flag():
    fid = teachers.create("boss", "pw", is_admin=True)
    other = teachers.create("helper", "pw")
    assert teachers.get(fid) == {"id": fid, "username": "boss", "is_admin": True}
    assert teachers.get(other) == {"id": other, "username": "helper", "is_admin": False}


def test_startup_seeds_the_admin_from_settings(monkeypatch, conn):
    assert settings.admin_username == "admin"  # the default, so only the password is needed
    monkeypatch.setattr(settings, "admin_password", "pw1")
    with TestClient(app) as c:
        assert _login(c, "admin", "pw1") == 200
        token = c.post("/api/teacher/login", json={"username": "admin", "password": "pw1"}).json()["token"]
        me = c.get("/api/teacher/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["username"] == "admin" and me["is_admin"] is True
    assert _count(conn) == 1


def test_startup_honours_a_custom_admin_username(monkeypatch, conn):
    monkeypatch.setattr(settings, "admin_username", "  joe ")
    monkeypatch.setattr(settings, "admin_password", "pw1")
    with TestClient(app) as c:
        assert _login(c, "joe", "pw1") == 200
    assert _row(conn, "joe")["is_admin"] == 1


def test_startup_resets_the_password_when_the_variable_changed(monkeypatch):
    teachers.create("admin", "old", is_admin=True)
    monkeypatch.setattr(settings, "admin_password", "new")
    with TestClient(app) as c:
        assert _login(c, "admin", "old") == 401
        assert _login(c, "admin", "new") == 200


def test_startup_without_a_password_seeds_nothing_and_warns_once(conn, caplog):
    assert settings.admin_password == ""
    with caplog.at_level("WARNING", logger="app.main"):
        with TestClient(app):
            pass
    assert _count(conn) == 0
    warned = [r for r in caplog.records if r.levelname == "WARNING" and "TLP_ADMIN_PASSWORD" in r.getMessage()]
    assert len(warned) == 1


@pytest.mark.parametrize("username,password,fragment", [("", "pw", "username"), ("admin", "x" * 73, "72 bytes")])
def test_startup_with_an_unusable_value_warns_and_still_starts(monkeypatch, caplog, conn, username, password, fragment):
    monkeypatch.setattr(settings, "admin_username", username)
    monkeypatch.setattr(settings, "admin_password", password)
    with caplog.at_level("WARNING", logger="app.main"):
        with TestClient(app) as c:
            assert c.get("/api/health").status_code == 200
    assert _count(conn) == 0
    warned = [r for r in caplog.records if r.levelname == "WARNING" and fragment in r.getMessage()]
    assert len(warned) == 1
    assert "TLP_ADMIN_USERNAME" in warned[0].getMessage()
