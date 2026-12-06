import pytest

from app.services import convert
from app.services.convert import ConvertError
from fixtures import make_pptx

pytestmark = pytest.mark.usefixtures("fake_convert")

PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _upload(c, lid, tmp_path, n=3, name="deck.pptx"):
    p = tmp_path / name
    make_pptx.build(p, [(f"T{i}", f"n{i}") for i in range(1, n + 1)])
    with p.open("rb") as f:
        return c.put(f"/api/teacher/lessons/{lid}/deck", files={"file": (name, f, PPTX)})


@pytest.fixture
def lid(teacher_client):
    r = teacher_client.post("/api/teacher/lessons", json={"title": "  Cells "})
    assert r.status_code == 201
    return r.json()["id"]


def test_create_list_rename_delete(teacher_client, lid):
    c = teacher_client
    assert c.get("/api/teacher/lessons").json()[0]["title"] == "Cells"
    assert c.patch(f"/api/teacher/lessons/{lid}", json={"title": "Mitosis"}).json()["title"] == "Mitosis"
    assert c.post("/api/teacher/lessons", json={"title": " "}).status_code == 422
    assert c.patch(f"/api/teacher/lessons/{lid}", json={"title": "x" * 81}).status_code == 422
    assert c.delete(f"/api/teacher/lessons/{lid}").status_code == 204
    assert c.get(f"/api/teacher/lessons/{lid}").status_code == 404


def test_detail_shape(teacher_client, lid, tmp_path):
    d = teacher_client.get(f"/api/teacher/lessons/{lid}").json()
    assert d == {"id": lid, "title": "Cells", "deck": None, "handout": None, "steps": [],
                 "problems": [], "module_types": [
                     {"type": "slides", "label": "Slides"},
                     {"type": "interactive", "label": "Interactive"}]}
    r = _upload(teacher_client, lid, tmp_path)
    assert r.status_code == 202
    d = teacher_client.get(f"/api/teacher/lessons/{lid}").json()
    assert d["deck"]["status"] == "ready" and d["deck"]["slide_count"] == 3
    assert d["deck"]["slides"][0]["image"].startswith("/api/files/")


def test_steps_roundtrip_and_422_shape(teacher_client, lid, tmp_path):
    c = teacher_client
    _upload(c, lid, tmp_path)
    ok = c.put(f"/api/teacher/lessons/{lid}/steps", json={"steps": [
        {"type": "slides", "title": "Intro", "settings": {"first": 1, "last": 2}}]})
    assert ok.status_code == 200
    assert ok.json()["steps"][0]["title"] == "Intro" and ok.json()["problems"] == []
    bad = c.put(f"/api/teacher/lessons/{lid}/steps", json={"steps": [
        {"type": "slides", "title": "", "settings": {"first": 1, "last": 2}},
        {"type": "slides", "title": "", "settings": {"first": 3, "last": 9}}]})
    assert bad.status_code == 422
    assert bad.json()["detail"]["step"] == 1 and bad.json()["detail"]["message"]


def test_replace_steps_rejects_unknown_type_over_http(teacher_client, lid, tmp_path):
    _upload(teacher_client, lid, tmp_path)
    r = teacher_client.put(f"/api/teacher/lessons/{lid}/steps",
                           json={"steps": [{"type": "quiz", "title": "", "settings": {}}]})
    assert r.status_code == 422
    assert r.json()["detail"] == {"step": 0, "message": "Unknown step type"}


def test_upload_too_big_is_413(teacher_client, lid, monkeypatch):
    from app.api.teacher import lessons as api

    monkeypatch.setattr(api, "MAX_UPLOAD", 1024)
    r = teacher_client.put(f"/api/teacher/lessons/{lid}/deck",
                           files={"file": ("big.pptx", b"x" * 2048, PPTX)})
    assert r.status_code == 413 and r.json()["detail"] == "That file is over 50 MB."
    assert teacher_client.get(f"/api/teacher/lessons/{lid}").json()["deck"] is None


def test_non_pptx_is_415(teacher_client, lid):
    for name in ("deck.ppt", "deck.pdf", "pptx", "deck.pptx.exe"):
        r = teacher_client.put(f"/api/teacher/lessons/{lid}/deck",
                               files={"file": (name, b"abc", "application/octet-stream")})
        assert r.status_code == 415, name
        assert r.json()["detail"] == "Upload a PowerPoint file (.pptx)."


def test_uppercase_extension_is_accepted(teacher_client, lid, tmp_path):
    assert _upload(teacher_client, lid, tmp_path, name="DECK.PPTX").status_code == 202


def test_conversion_failure_shows_error(teacher_client, lid, tmp_path):
    def boom(path, workdir):
        raise ConvertError("x")

    convert.set_converter(boom)
    assert _upload(teacher_client, lid, tmp_path).status_code == 202
    deck = teacher_client.get(f"/api/teacher/lessons/{lid}").json()["deck"]
    assert (deck["status"], deck["error"], deck["slides"]) == ("failed", "x", [])


def test_reupload_while_converting_is_409(teacher_client, lid, tmp_path):
    from app import db

    _upload(teacher_client, lid, tmp_path)
    with db.transaction() as conn:
        conn.execute("UPDATE decks SET status = 'converting'")
    r = _upload(teacher_client, lid, tmp_path, n=2, name="b.pptx")
    assert r.status_code == 409
    assert r.json()["detail"] == "The slides are still converting. Try again in a moment."


def test_other_teachers_lesson_is_404(teacher_client, helper_client, lid, tmp_path):
    base = f"/api/teacher/lessons/{lid}"
    h = helper_client
    assert h.get(base).status_code == 404
    assert h.patch(base, json={"title": "x"}).status_code == 404
    assert h.delete(base).status_code == 404
    assert h.put(f"{base}/steps", json={"steps": []}).status_code == 404
    assert h.put(f"{base}/deck", files={"file": ("a.pptx", b"x", PPTX)}).status_code == 404
    assert h.get("/api/teacher/lessons").json() == []
    assert teacher_client.get(base).status_code == 200  # untouched


def test_requires_login(client):
    assert client.get("/api/teacher/lessons").status_code == 401


def test_malformed_step_over_http_is_422(teacher_client, lid, tmp_path):
    _upload(teacher_client, lid, tmp_path)
    r = teacher_client.put(f"/api/teacher/lessons/{lid}/steps",
                           json={"steps": [{"type": "slides", "title": "", "settings": "x"}]})
    assert r.status_code == 422 and r.json()["detail"]["step"] == 0
