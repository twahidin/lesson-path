from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import settings
from app.core import security
from app.main import app
from app.services import jobs, snapshot, step_states, teachers
from fakes import InlineExecutor


def _clock_at(offset: timedelta) -> str:
    """A `...Z` timestamp `offset` from the real now. Pin the clock to this, never to an
    absolute date: sessions last 12 h from the instant they were made, so a test that makes one
    under the real clock and uses it under a pinned date goes red when the calendar passes it."""
    return (datetime.now(UTC).replace(microsecond=0) + offset).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def clock():
    """`clock(seconds)` pins `db.now()` to whole `seconds` after one instant captured when the
    fixture was made, so +9 and +11 are exactly two seconds apart however slowly the test runs.
    Returns the pinned stamp. The instant is the next whole second, so the pinned clock never
    runs behind a stamp the real clock wrote while the test was set up."""
    base = datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=1)

    def pin(seconds: int) -> str:
        stamp = (base + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        db.set_clock(lambda: stamp)
        return stamp

    return pin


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
    snapshot.clear_cache()
    step_states.clear_limits()  # a fresh database reuses run and student ids
    yield
    db.set_clock(None)
    snapshot.clear_cache()
    step_states.clear_limits()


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


@pytest.fixture
def world(tmp_path, fake_convert):
    """A teacher `t1` with a lesson of a ready 5-slide deck and steps [slides 1-3, slides 4-5],
    a class `3A`, and a live run of the lesson with that class. Positions: step 0 is deck
    indices 0..2, step 1 is 3..4."""
    from types import SimpleNamespace

    from app.services import classes, decks, lessons, runs
    from fixtures import make_pptx

    tid = teachers.create("t1", "pw")
    lid = lessons.create(tid, "Cells")
    p = tmp_path / "deck.pptx"
    make_pptx.build(p, [(f"T{i}", f"note {i}") for i in range(1, 6)])
    decks.begin(tid, lid, p)
    lessons.replace_steps(tid, lid, [
        {"type": "slides", "title": "A", "settings": {"first": 1, "last": 3}},
        {"type": "slides", "title": "B", "settings": {"first": 4, "last": 5}},
    ])
    cid = classes.create(tid, "3A")
    rid = runs.start(tid, lid, cid)
    return SimpleNamespace(tid=tid, lid=lid, cid=cid, rid=rid, tmp_path=tmp_path)


@pytest.fixture
def with_steps(world):
    """`with_steps(n)`: end the world's run, give its lesson `n` one-slide steps, and start a
    fresh live run; returns `world` with `rid` pointing at the new run."""

    def build(n: int):
        from app.services import lessons, runs

        runs.end(world.rid)
        lessons.replace_steps(world.tid, world.lid, [
            {"type": "slides", "title": f"S{i}", "settings": {"first": 1, "last": 1}}
            for i in range(n)
        ])
        world.rid = runs.start(world.tid, world.lid, world.cid)
        return world

    return build


INTERACTIVE_HTML = b"<!doctype html><title>Angles</title><p>Drag the arm.</p>"


@pytest.fixture
def interactive(world):
    """End the world's run, give its lesson the steps [slides 1-3 "A", the interactive "Angles",
    slides 4-5 "B"] and start a fresh live run on step 0, so the interactive is locked until the
    class reaches it. Returns `world` with `rid` the new run, `steps` the three step ids, `iid`
    the interactive's id and `sha` its file."""
    from app.services import files, lessons, runs

    runs.end(world.rid)
    world.sha = files.put(INTERACTIVE_HTML, "text/html")
    saved = lessons.replace_steps(world.tid, world.lid, [
        {"type": "slides", "title": "A", "settings": {"first": 1, "last": 3}},
        {"type": "interactive", "title": "Angles",
         "settings": {"file": world.sha, "name": "angles.html"}},
        {"type": "slides", "title": "B", "settings": {"first": 4, "last": 5}},
    ])
    world.steps = [s["id"] for s in saved]
    world.iid = world.steps[1]
    world.rid = runs.start(world.tid, world.lid, world.cid)
    return world


@pytest.fixture
def with_handout(world):
    """`with_handout(data=None)`: end the world's run, give its lesson a handout (by default
    `two_blanks()`: "for", then "while") and start a fresh live run; returns `world` with `rid`
    pointing at the new run and `handout` the teacher's view of the handout."""

    def build(data: bytes | None = None):
        from app.services import handouts, runs
        from docx_fixtures import two_blanks

        runs.end(world.rid)
        world.handout = handouts.import_docx(
            world.tid, world.lid, data if data is not None else two_blanks(), "loops.docx"
        )
        world.rid = runs.start(world.tid, world.lid, world.cid)
        return world

    return build
