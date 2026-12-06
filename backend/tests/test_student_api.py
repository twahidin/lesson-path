import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.main import app
from app.services import lessons, runs, sessions, students

BASE = "/api/student"


@pytest.fixture
def me(world, client):
    sid = students.add(world.cid, "Aisha")
    client.headers["Authorization"] = f"Bearer {sessions.issue('student', sid)}"
    return client


def _state(c, run_rev=-1, me_rev=-1):
    return c.get(f"{BASE}/state", params={"run_rev": run_rev, "me_rev": me_rev})


def test_requires_a_student_token(client, teacher_client):
    assert TestClient(app).get(f"{BASE}/state").status_code == 401
    assert teacher_client.get(f"{BASE}/state").status_code == 401  # a teacher token is not a student's
    assert TestClient(app).post(f"{BASE}/move", json={"position": 0}).status_code == 401


def test_state_without_live_run_is_null_run_id(me, world):
    runs.end(world.rid)
    body = _state(me).json()
    assert body["run_id"] is None and body["class_name"] == "3A" and body["server_time"]
    assert "run" not in body and "me" not in body


def test_state_sends_run_only_when_rev_moved(me, world):
    first = _state(me).json()
    assert first["run_id"] == world.rid and first["class_name"] == "3A"
    assert first["run"]["rev"] == 0 and first["me"] == {"rev": 0, "position": None, "bounds": None, "opened": []}
    again = _state(me, run_rev=0, me_rev=0)
    assert again.status_code == 200
    body = again.json()
    assert "run" not in body and "me" not in body and body["run_id"] == world.rid
    runs.move(world.rid, "next", expected=(0, 0))
    moved = _state(me, run_rev=0, me_rev=0).json()
    assert moved["run"]["rev"] == 1 and moved["run"]["current_slide"] == 1 and "me" not in moved


def test_state_sends_me_only_when_member_rev_moved(me, world):
    runs.open_stretch(world.rid, 0, 1)
    _state(me)
    assert me.post(f"{BASE}/move", json={"position": 1}).status_code == 200
    body = _state(me, run_rev=1, me_rev=0).json()
    assert body["me"]["rev"] == 1 and body["me"]["position"] == 1 and "run" not in body


def test_state_defaults_send_everything(me, world):
    body = me.get(f"{BASE}/state").json()
    assert "run" in body and "me" in body


def test_snapshot_has_no_speaker_notes(me, world):
    raw = _state(me).text
    assert '"slides"' in raw  # the snapshot really is in the body
    assert "note 1" not in raw and "notes" not in raw


def test_poll_is_cheap_when_unchanged(me, world, monkeypatch):
    from app.services import snapshot

    _state(me)
    built = []
    real = snapshot._build
    monkeypatch.setattr(snapshot, "_build", lambda *a: (built.append(1), real(*a))[1])
    for _ in range(3):
        _state(me, run_rev=0, me_rev=0)
    assert built == []


def test_move_self_outside_stretch_is_409(me, world):
    r = me.post(f"{BASE}/move", json={"position": 0})
    assert r.status_code == 409 and r.json()["detail"] == "Your teacher is leading right now"


def test_move_without_a_live_run_is_409(me, world):
    runs.end(world.rid)
    r = me.post(f"{BASE}/move", json={"position": 0})
    assert r.status_code == 409 and r.json()["detail"] == "There's no live lesson right now"


def test_move_self_to_done(me, world):
    runs.open_stretch(world.rid, 0, 1)
    r = me.post(f"{BASE}/move", json={"position": 2})
    assert r.status_code == 200
    assert r.json() == {"me": {"rev": 1, "position": 2, "bounds": [0, 1], "opened": []}}


def test_move_validation(me, world):
    runs.open_stretch(world.rid, 0, 1)
    r = me.post(f"{BASE}/move", json={"position": 3})
    assert r.status_code == 422 and "isn't part of the open stretch" in r.json()["detail"]
    for bad in (True, "1", 1.5, None):
        assert me.post(f"{BASE}/move", json={"position": bad}).status_code == 422
    assert me.post(f"{BASE}/move", json={}).status_code == 422


def test_opened_records_and_is_idempotent(me, world):
    sid = lessons.steps(world.lid)[0]["id"]
    assert me.post(f"{BASE}/opened", json={"step_id": sid}).status_code == 204
    assert me.post(f"{BASE}/opened", json={"step_id": sid}).status_code == 204
    assert _state(me).json()["me"] == {"rev": 1, "position": None, "bounds": None, "opened": [sid]}


def test_opened_refuses_a_locked_step(me, with_steps):
    world = with_steps(3)
    ids = [s["id"] for s in lessons.steps(world.lid)]
    r = me.post(f"{BASE}/opened", json={"step_id": ids[2]})
    assert r.status_code == 409 and r.json()["detail"] == "That step isn't open yet"
    assert _state(me).json()["me"]["opened"] == []
    assert me.post(f"{BASE}/opened", json={"step_id": ids[0]}).status_code == 204
    runs.move(world.rid, "next", expected=(0, 0))
    assert me.post(f"{BASE}/opened", json={"step_id": ids[0]}).status_code == 204  # review
    assert me.post(f"{BASE}/opened", json={"step_id": ids[1]}).status_code == 204  # open


def test_opened_rejects_step_of_another_lesson(me, world):
    other = lessons.create(world.tid, "Other")
    from app import db

    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO steps (lesson_id, position, type, title, settings_json, created_at)"
            " VALUES (?, 0, 'slides', 'X', '{}', ?)", (other, db.now()))
        foreign = cur.lastrowid
    assert me.post(f"{BASE}/opened", json={"step_id": foreign}).status_code == 404
    assert me.post(f"{BASE}/opened", json={"step_id": 99999}).status_code == 404
    assert _state(me).json()["me"]["opened"] == []


def test_opened_without_a_live_run_is_409(me, world):
    runs.end(world.rid)
    sid = lessons.steps(world.lid)[0]["id"]
    r = me.post(f"{BASE}/opened", json={"step_id": sid})
    assert r.status_code == 409 and r.json()["detail"] == "There's no live lesson right now"


# --- the route guard: a student's identity comes from the token, never from the path -----------

def _student_operations(application):
    spec = application.openapi()
    return [
        (path, method, op)
        for path, item in spec["paths"].items()
        if path.startswith(BASE)
        for method, op in item.items()
    ]


def _path_parameters(application) -> list[str]:
    return [f"{m.upper()} {p}" for p, m, _ in _student_operations(application) if "{" in p]


PATH_PARAMETER_EXCEPTIONS: list[str] = []


def test_student_route_takes_no_ids():
    paths = {p for p, _, _ in _student_operations(app)}
    assert {f"{BASE}/state", f"{BASE}/move", f"{BASE}/opened"} <= paths  # not a vacuous loop
    assert _path_parameters(app) == PATH_PARAMETER_EXCEPTIONS


def test_the_path_parameter_check_can_fail():
    throwaway = FastAPI()
    r = APIRouter(prefix=BASE)

    @r.get("/runs/{run_id}")
    def by_run(run_id: int): ...

    @r.post("/students/{student_id}/move")
    def by_student(student_id: int): ...

    @r.post("/move")
    def fine(position: int): ...

    throwaway.include_router(r)
    assert _path_parameters(throwaway) == [
        f"GET {BASE}/runs/{{run_id}}",
        f"POST {BASE}/students/{{student_id}}/move",
    ]
