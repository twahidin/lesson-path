from app import db
from app.config import settings


def test_health_reports_schema_and_converter(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert body["schema"] == len(list(db.MIGRATIONS_DIR.glob("*.sql")))
    assert body["converter"] in ("libreoffice", "fake")


def test_health_converter_follows_the_fake_setting(client, monkeypatch):
    monkeypatch.setattr(settings, "fake_converter", True)
    assert client.get("/api/health").json()["converter"] == "fake"
    monkeypatch.setattr(settings, "fake_converter", False)
    assert client.get("/api/health").json()["converter"] == "libreoffice"


def test_blocked_is_409(client):
    from app.core.errors import Blocked
    from app.main import app

    def refuse():
        raise Blocked("slide 12 is past the end of the deck")

    app.add_api_route("/api/_test/blocked", refuse)
    try:
        r = client.get("/api/_test/blocked")
    finally:
        app.router.routes.pop()
    assert r.status_code == 409
    assert r.json() == {"detail": "slide 12 is past the end of the deck"}
    assert "x-process-time" in r.headers  # answered inside the middleware, like any response
