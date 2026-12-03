"""Teacher accounts are the admin's: list, create and delete under /api/teacher/accounts
need the admin flag. A plain teacher keeps everything else."""

import pytest

from app.services import teachers

A = "/api/teacher/accounts"


def _usernames(client) -> list[str]:
    r = client.get(A)
    assert r.status_code == 200
    return [row["username"] for row in r.json()]


def test_admin_lists_every_account_with_its_flag(teacher_client):
    teachers.create("helper", "pw")
    rows = teacher_client.get(A).json()
    assert [(r["username"], r["is_admin"]) for r in rows] == [("root", True), ("helper", False)]
    assert set(rows[0]) == {"id", "username", "is_admin", "created_at"}


def test_admin_creates_a_plain_teacher_who_can_sign_in(teacher_client, client):
    r = teacher_client.post(A, json={"username": "  helper ", "password": "secret"})
    assert r.status_code == 201
    fid = r.json()["id"]
    assert teachers.get(fid) == {"id": fid, "username": "helper", "is_admin": False}
    login = client.post("/api/teacher/login", json={"username": "helper", "password": "secret"})
    assert login.status_code == 200
    assert _usernames(teacher_client) == ["root", "helper"]


def test_create_refuses_a_duplicate_username_with_409(teacher_client):
    assert teacher_client.post(A, json={"username": "root", "password": "x"}).status_code == 409
    assert _usernames(teacher_client) == ["root"]


@pytest.mark.parametrize("body", [
    {"username": "", "password": "pw"},
    {"username": "   ", "password": "pw"},
    {"username": "a", "password": ""},
    {"username": "a", "password": "x" * 73},
    {"username": "a"},
])
def test_create_refuses_an_unusable_username_or_password_with_422(teacher_client, body):
    assert teacher_client.post(A, json=body).status_code == 422
    assert _usernames(teacher_client) == ["root"]


def test_admin_deletes_a_teacher_and_their_live_session_dies(teacher_client, helper_client):
    fid = teachers.authenticate("helper", "pw")
    assert helper_client.get("/api/teacher/me").status_code == 200
    assert teacher_client.delete(f"{A}/{fid}").status_code == 204
    assert teachers.get(fid) is None
    assert _usernames(teacher_client) == ["root"]
    # The deleted account's token opens nothing any more, routes with the plain dependency included.
    assert helper_client.get("/api/teacher/me").status_code == 401


def test_delete_of_an_unknown_id_is_404(teacher_client):
    assert teacher_client.delete(f"{A}/999").status_code == 404


def test_an_admin_account_cannot_be_deleted(teacher_client):
    rid = teachers.authenticate("root", "pw")
    r = teacher_client.delete(f"{A}/{rid}")
    assert r.status_code == 409
    assert teachers.get(rid) is not None
    assert teacher_client.get("/api/teacher/me").status_code == 200


def test_a_plain_teacher_gets_403_on_every_account_route(helper_client):
    assert helper_client.get(A).status_code == 403
    assert helper_client.post(A, json={"username": "x", "password": "pw"}).status_code == 403
    hid = teachers.authenticate("helper", "pw")
    assert helper_client.delete(f"{A}/{hid}").status_code == 403
    assert teachers.get(hid) is not None
    assert teachers.authenticate("x", "pw") is None


def test_account_routes_need_a_token_at_all(client):
    assert client.get(A).status_code == 401


def test_me_tells_the_console_who_is_admin(teacher_client, helper_client):
    assert teacher_client.get("/api/teacher/me").json()["is_admin"] is True
    assert helper_client.get("/api/teacher/me").json()["is_admin"] is False
