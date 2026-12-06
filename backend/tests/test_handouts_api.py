import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.docx_reader import NOT_DOCX
from docx_fixtures import sample_handout

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def lid(teacher_client):
    r = teacher_client.post("/api/teacher/lessons", json={"title": "Loops"})
    assert r.status_code == 201
    return r.json()["id"]


def _put(c, lid, data=None, name="loops.docx"):
    data = sample_handout() if data is None else data
    return c.put(f"/api/teacher/lessons/{lid}/handout", files={"file": (name, data, DOCX)})


def test_upload_gives_the_teacher_view(teacher_client, lid):
    r = _put(teacher_client, lid)
    assert r.status_code == 200
    body = r.json()
    assert (body["version"], body["filename"], body["report"]) == (1, "loops.docx", [])
    assert [b["number"] for b in body["blanks"]] == [1, 2, 3, 4, 5, 6]
    assert set(body["blanks"][0]) == {
        "id", "section_id", "number", "answers", "match_case", "code", "answered"
    }
    assert set(body["sections"][0]) == {"id", "position", "heading", "slides", "blocks"}
    assert teacher_client.get(f"/api/teacher/lessons/{lid}/handout").json() == body


def test_lesson_detail_carries_the_handout_summary(teacher_client, lid):
    base = f"/api/teacher/lessons/{lid}"
    assert teacher_client.get(base).json()["handout"] is None
    _put(teacher_client, lid)
    assert teacher_client.get(base).json()["handout"] == {"version": 1, "sections": 3, "blanks": 6}


def test_no_handout_is_404_and_delete_is_204(teacher_client, lid):
    base = f"/api/teacher/lessons/{lid}/handout"
    assert teacher_client.get(base).status_code == 404
    _put(teacher_client, lid)
    r = teacher_client.delete(base)
    assert r.status_code == 204 and r.content == b""
    assert teacher_client.get(base).status_code == 404
    assert teacher_client.get(f"/api/teacher/lessons/{lid}").json()["handout"] is None


def test_non_docx_is_415(teacher_client, lid):
    for name in ("notes.doc", "notes.pdf", "docx", "notes.docx.exe"):
        r = _put(teacher_client, lid, b"abc", name)
        assert r.status_code == 415, name
        assert r.json()["detail"] == "Upload a Word file (.docx)."


def test_uppercase_extension_is_accepted(teacher_client, lid):
    assert _put(teacher_client, lid, name="LOOPS.DOCX").status_code == 200


def test_over_20_mb_is_413(teacher_client, lid, monkeypatch):
    from app.api.teacher import handouts as api

    assert api.MAX_UPLOAD == 20 * 1024 * 1024
    monkeypatch.setattr(api, "MAX_UPLOAD", 1024)
    r = _put(teacher_client, lid, b"x" * 1025)
    assert r.status_code == 413 and r.json()["detail"] == "That file is over 20 MB."
    assert teacher_client.get(f"/api/teacher/lessons/{lid}").json()["handout"] is None


def test_an_unreadable_file_is_422_with_its_reason(teacher_client, lid):
    r = _put(teacher_client, lid, b"not a word file")
    assert r.status_code == 422 and r.json()["detail"] == NOT_DOCX


def test_another_teachers_lesson_is_404(teacher_client, helper_client, lid):
    _put(teacher_client, lid)
    base = f"/api/teacher/lessons/{lid}/handout"
    h = helper_client
    assert h.get(base).status_code == 404
    assert _put(h, lid).status_code == 404
    assert h.delete(base).status_code == 404
    assert teacher_client.get(base).json()["version"] == 1  # untouched


def test_the_teachers_copy_is_never_served(teacher_client, lid, conn):
    _put(teacher_client, lid)
    sha = conn.execute("SELECT source_sha FROM handouts").fetchone()[0]
    assert teacher_client.get(f"/api/files/{sha}").status_code == 404
    view = teacher_client.get(f"/api/teacher/lessons/{lid}/handout").json()
    img = view["sections"][2]["blocks"][-1]
    assert teacher_client.get(img["src"]).status_code == 200


def test_requires_login(lid):
    anonymous = TestClient(app)  # `teacher_client` is the `client` fixture, signed in
    base = f"/api/teacher/lessons/{lid}/handout"
    assert anonymous.get(base).status_code == 401
    assert _put(anonymous, lid).status_code == 401
    assert anonymous.delete(base).status_code == 401
