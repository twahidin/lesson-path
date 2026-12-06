import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import files, lesson_runtime
from app.services.interactives import CDNS, POLICY

PAGE = (
    '<!doctype html><html><head><meta charset="utf-8"><title>t</title></head>'
    "<body><script>var x = 1;</script></body></html>"
)


@pytest.fixture
def lid(teacher_client):
    r = teacher_client.post("/api/teacher/lessons", json={"title": "Loops"})
    assert r.status_code == 201
    return r.json()["id"]


def _post(c, lid, data=PAGE.encode(), name="game.html"):
    return c.post(
        f"/api/teacher/lessons/{lid}/interactives", files={"file": (name, data, "text/html")}
    )


def _served(teacher_client, client, lid, data=PAGE.encode()):
    body = _post(teacher_client, lid, data).json()
    return client.get(f"/api/interactives/{body['file']}")


def test_upload_stores_the_file(teacher_client, lid):
    r = _post(teacher_client, lid)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"file", "name", "size"}
    assert (body["name"], body["size"]) == ("game.html", len(PAGE.encode()))
    assert files.mime_of(body["file"]) == "text/html"


def test_htm_and_uppercase_are_accepted(teacher_client, lid):
    assert _post(teacher_client, lid, name="Game.HTM").status_code == 200


def test_a_bom_is_allowed_and_not_served(teacher_client, client, lid):
    r = _served(teacher_client, client, lid, b"\xef\xbb\xbf" + PAGE.encode())
    assert r.status_code == 200
    assert "﻿" not in r.text and "tlp-runtime" in r.text


def test_interactive_is_served_sandboxed_and_offline(teacher_client, client, lid):
    r = _served(teacher_client, client, lid)
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    assert csp == POLICY
    assert "allow-same-origin" not in csp
    assert "connect-src 'none'" in csp
    assert "form-action 'none'" in csp and "frame-src 'none'" in csp
    assert CDNS in csp
    assert r.headers["content-type"] == "text/html; charset=utf-8"
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"


def test_runtime_comes_before_the_pages_own_scripts(teacher_client, client, lid):
    text = _served(teacher_client, client, lid).text
    assert text.index('<meta charset="utf-8">') < text.index(lesson_runtime.TAG)
    assert text.index(lesson_runtime.TAG) < text.index("<script>var x")


def test_only_html_is_served_here(teacher_client, client):
    sha = files.put(b"<p>x</p>", "image/png")  # valid UTF-8: only the mime check refuses it
    assert client.get(f"/api/interactives/{sha}").status_code == 404
    assert client.get(f"/api/interactives/{'0' * 64}").status_code == 404
    assert client.get("/api/interactives/not-a-hash").status_code == 404


def test_the_files_route_still_refuses_html(teacher_client, client, lid):
    sha = _post(teacher_client, lid).json()["file"]
    assert client.get(f"/api/files/{sha}").status_code == 404


def test_not_html_is_415(teacher_client, lid):
    assert _post(teacher_client, lid, name="game.pptx").status_code == 415
    assert _post(teacher_client, lid, name="game").status_code == 415


def test_over_5_mb_is_413(teacher_client, lid):
    r = _post(teacher_client, lid, data=b"a" * (5 * 1024 * 1024 + 1))
    assert r.status_code == 413
    assert _post(teacher_client, lid, data=b"a" * (5 * 1024 * 1024)).status_code == 200


def test_non_utf8_is_422_with_advice(teacher_client, lid):
    r = _post(teacher_client, lid, data=b"<p>caf\xe9</p>")
    assert r.status_code == 422
    assert r.json() == {"detail": "Save the file as UTF-8 and upload it again"}


def test_another_teachers_lesson_is_404(helper_client, teacher_client, lid):
    assert _post(helper_client, lid).status_code == 404


def test_requires_login(lid):
    assert _post(TestClient(app), lid).status_code == 401
