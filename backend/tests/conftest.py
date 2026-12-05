from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.core import security
from app.main import app
from app.services import jobs, teachers
from fakes import InlineExecutor


def _clock_at(offset: timedelta) -> str:
    """A `...Z` timestamp `offset` from the real now. Pin the clock to this, never to an
    absolute date: sessions last 12 h from the instant they were made, so a test that makes one
    under the real clock and uses it under a pinned date goes red when the calendar passes it."""
    return (datetime.now(UTC).replace(microsecond=0) + offset).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def clock_at():
    """`clock_at(timedelta(...))`: a `...Z` timestamp relative to the real now, for `db.set_clock`."""
    return _clock_at


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "t.sqlite"))
    monkeypatch.setattr(settings, "files_dir", str(tmp_path / "files"))
    c = db.connect()
    try:
        db.migrate(c)
    finally:
        c.close()
    yield
    db.set_clock(None)


@pytest.fixture(autouse=True)
def _inline_jobs():
    """Jobs run on the calling thread, so one has finished when `jobs.start` returns."""
    jobs.set_executor(InlineExecutor())
    yield
    jobs.set_executor(None)


@pytest.fixture(autouse=True)
def _fast_bcrypt(monkeypatch):
    monkeypatch.setattr(security, "BCRYPT_ROUNDS", 4)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def conn():
    c = db.connect()
    try:
        yield c
    finally:
        c.close()


def _signed_in(username: str, password: str, *, is_admin: bool) -> TestClient:
    teachers.create(username, password, is_admin=is_admin)
    c = TestClient(app)
    r = c.post("/api/teacher/login", json={"username": username, "password": password})
    assert r.status_code == 200
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


@pytest.fixture
def teacher_client(client):
    """The admin `root`/`pw` (the account that can do everything, which is what most console
    tests need), logged in through the real route. Same object as `client`."""
    teachers.create("root", "pw", is_admin=True)
    r = client.post("/api/teacher/login", json={"username": "root", "password": "pw"})
    assert r.status_code == 200
    client.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return client


@pytest.fixture
def helper_client():
    """A plain (non-admin) teacher `helper`/`pw`, logged in through the real route: the account
    the admin creates from the console, which cannot manage accounts."""
    return _signed_in("helper", "pw", is_admin=False)


@pytest.fixture
def fake_convert():
    """Slide conversion draws placeholder slides instead of calling LibreOffice. Opt-in:
    test_convert checks the real selection logic and must not see an override."""
    from app.services import convert

    convert.set_converter(convert.fake_converter)
    yield
    convert.set_converter(None)
