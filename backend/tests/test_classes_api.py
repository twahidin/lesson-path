import pytest

from app.core import codes
from app.services import classes, teachers


def test_class_lifecycle(teacher_client):
    r = teacher_client.post("/api/teacher/classes", json={"name": "  3A  "})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert len(r.json()["code"]) == codes.CODE_LENGTH
    listed = teacher_client.get("/api/teacher/classes").json()
    assert [(c["id"], c["name"], c["student_count"]) for c in listed] == [(cid, "3A", 0)]
    assert set(listed[0]) == {"id", "name", "code", "student_count", "live_run_id"}
    assert teacher_client.patch(f"/api/teacher/classes/{cid}", json={"name": "3B"}).status_code == 200
    assert teacher_client.get(f"/api/teacher/classes/{cid}").json()["name"] == "3B"
    assert teacher_client.delete(f"/api/teacher/classes/{cid}").status_code == 204
    assert teacher_client.get(f"/api/teacher/classes/{cid}").status_code == 404


def test_requires_sign_in(client):
    assert client.get("/api/teacher/classes").status_code == 401


def test_blank_class_name_is_422(teacher_client):
    assert teacher_client.post("/api/teacher/classes", json={"name": "  "}).status_code == 422


def test_another_teachers_class_is_404(teacher_client, helper_client):
    cid = teacher_client.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    base = f"/api/teacher/classes/{cid}"
    assert helper_client.get(base).status_code == 404
    assert helper_client.patch(base, json={"name": "x"}).status_code == 404
    assert helper_client.delete(base).status_code == 404
    assert helper_client.post(f"{base}/roster", json={"text": "Aisha"}).status_code == 404
    assert helper_client.post(f"{base}/students", json={"name": "Aisha"}).status_code == 404
    assert helper_client.get("/api/teacher/classes").json() == []
    assert teacher_client.get(base).status_code == 200


def test_roster_upload_and_student_actions(teacher_client):
    cid = teacher_client.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    base = f"/api/teacher/classes/{cid}"
    r = teacher_client.post(f"{base}/roster", json={"text": "Name,ID\nAisha,S1\nBen\n"})
    assert r.status_code == 201
    assert [(s["name"], s["student_ref"]) for s in r.json()] == [("Aisha", "S1"), ("Ben", "")]
    detail = teacher_client.get(base).json()
    assert detail["code"] and [s["name"] for s in detail["students"]] == ["Aisha", "Ben"]
    sid = detail["students"][0]["id"]
    new = teacher_client.post(f"{base}/students/{sid}/pin").json()["pin"]
    assert len(new) == 4
    assert teacher_client.get(base).json()["students"][0]["pin"] == new
    assert teacher_client.post(f"{base}/students/{sid}/unlock").status_code == 204
    assert teacher_client.delete(f"{base}/students/{sid}").status_code == 204
    assert [s["name"] for s in teacher_client.get(base).json()["students"]] == ["Ben"]
    assert teacher_client.delete(f"{base}/students/{sid}").status_code == 404


def test_roster_problems_are_422_and_write_nothing(teacher_client):
    cid = teacher_client.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    base = f"/api/teacher/classes/{cid}"
    r = teacher_client.post(f"{base}/roster", json={"text": "Aisha\naisha\n"})
    assert r.status_code == 422
    assert r.json()["detail"] == {"problems": ["Line 2: Aisha is already on line 1"]}
    assert teacher_client.get(base).json()["students"] == []
    teacher_client.post(f"{base}/students", json={"name": "Ben"})
    r = teacher_client.post(f"{base}/roster", json={"text": "Cara\nben\n"})
    assert r.status_code == 422 and r.json()["detail"]["problems"]
    assert [s["name"] for s in teacher_client.get(base).json()["students"]] == ["Ben"]


def test_add_one_student(teacher_client):
    cid = teacher_client.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    base = f"/api/teacher/classes/{cid}/students"
    r = teacher_client.post(base, json={"name": "Aisha", "student_ref": "S1"})
    assert r.status_code == 201 and r.json()["name"] == "Aisha" and len(r.json()["pin"]) == 4
    assert teacher_client.post(base, json={"name": "AISHA"}).status_code == 409
    assert teacher_client.post(base, json={"name": " "}).status_code == 422


def test_by_code_finds_a_class_however_it_is_typed():
    cid = classes.create(teachers.create("t", "pw"), "3A")
    code = classes.get_owned(1, cid)["code"]
    assert classes.by_code(f" {code.lower()[:3]}-{code[3:]} ")["id"] == cid
    assert classes.by_code("") is None
    assert classes.by_code("ZZZZZZ") is None


def test_create_draws_an_unused_code(monkeypatch):
    tid = teachers.create("t", "pw")
    first = classes.create(tid, "A")
    taken = classes.get_owned(tid, first)["code"]
    draws = iter([taken, taken, "ABCDEF"])
    monkeypatch.setattr(classes.codes, "new_join_code", lambda: next(draws))
    second = classes.create(tid, "B")
    assert classes.get_owned(tid, second)["code"] == "ABCDEF"
