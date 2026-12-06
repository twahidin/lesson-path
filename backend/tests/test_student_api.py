from collections.abc import Iterator

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.main import app
from app.services import answers, classes, handouts, lessons, runs, sessions, students
from docx_fixtures import two_blanks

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


# --- the handout and the student's answers ------------------------------------------------------

HANDOUT = f"{BASE}/handout"
SAVE = f"{BASE}/handout/answers"
TAB = "tab-aaaaaaaa"
NO_LIVE = "There's no live lesson right now"


@pytest.fixture
def hw(with_handout, client):
    """A live run of a lesson whose handout has two blanks ("for", "while"); `client` is signed
    in as a student of the class."""
    w = with_handout()
    w.sid = students.add(w.cid, "Aisha")
    client.headers["Authorization"] = f"Bearer {sessions.issue('student', w.sid)}"
    w.client = client
    w.b1, w.b2 = [b["id"] for b in w.handout["blanks"]]
    return w


def _items(*items):
    return [{"blank_id": b, "value": v, "seq": s} for b, v, s in items]


def _save(c, *items, client=TAB):
    return c.post(SAVE, json={"client": client, "answers": _items(*items)})


def test_handout_routes_require_a_student_token(hw, teacher_client):
    anon = TestClient(app)
    assert anon.get(HANDOUT).status_code == 401
    assert anon.post(SAVE, json={"client": TAB, "answers": []}).status_code == 401
    assert teacher_client.get(HANDOUT).status_code == 401


def test_handout_carries_the_students_own_answers(hw):
    c = hw.client
    first = c.get(HANDOUT)
    assert first.status_code == 200
    body = first.json()
    assert set(body) == {"version", "sections", "blanks", "answers", "released"}
    assert body["blanks"] == [{"id": hw.b1, "code": False}, {"id": hw.b2, "code": False}]
    assert body["answers"] == {} and body["released"] is False
    r = _save(c, (hw.b1, "for", 1))
    assert (r.status_code, r.json()) == (200, {"saved": [hw.b1], "ignored": []})
    assert c.get(HANDOUT).json()["answers"] == {str(hw.b1): "for"}


def test_handout_after_release_carries_results(hw):
    _save(hw.client, (hw.b1, "while", 1))
    answers.release(hw.rid)
    body = hw.client.get(HANDOUT).json()
    assert body["released"] is True
    assert body["results"] == {
        str(hw.b1): {"correct": False, "accepted": ["for"]},
        str(hw.b2): {"correct": False, "accepted": ["while"]},
    }


def test_fixing_the_key_after_release_reaches_the_student(hw):
    """The teacher fixes a blank's answers after release: the student's next poll carries a new
    handout version, and the handout fetched again marks the same value with the new key."""
    c = hw.client
    _save(c, (hw.b1, "while", 1))
    answers.release(hw.rid)
    first = _state(c).json()["run"]
    assert c.get(HANDOUT).json()["results"][str(hw.b1)]["correct"] is False
    handouts.edit_blank(hw.tid, hw.lid, hw.b1, answers=["for", "while"], match_case=None)
    run = _state(c, run_rev=first["rev"]).json()["run"]
    assert run["rev"] == first["rev"] + 1
    assert run["handout"] == {"version": first["handout"]["version"] + 1}
    body = c.get(HANDOUT).json()
    assert body["version"] == run["handout"]["version"]
    assert body["results"][str(hw.b1)] == {"correct": True, "accepted": ["for", "while"]}


def test_fixing_the_key_before_release_moves_nothing(hw):
    c = hw.client
    first = _state(c).json()["run"]
    handouts.edit_blank(hw.tid, hw.lid, hw.b1, answers=["for", "while"], match_case=None)
    assert "run" not in _state(c, run_rev=first["rev"]).json()
    assert c.get(HANDOUT).json()["version"] == first["handout"]["version"]


def test_handout_without_a_live_run_is_409(hw):
    runs.end(hw.rid)
    r = hw.client.get(HANDOUT)
    assert (r.status_code, r.json()["detail"]) == (409, NO_LIVE)


def test_handout_of_a_lesson_without_one_is_404(me, world):
    r = me.get(HANDOUT)
    assert (r.status_code, r.json()["detail"]) == (404, "This lesson has no handout")


def test_save_lists_what_it_ignored(hw):
    assert _save(hw.client, (hw.b1, "five", 5)).json() == {"saved": [hw.b1], "ignored": []}
    r = _save(hw.client, (hw.b1, "three", 3), (hw.b2, "while", 4))
    assert (r.status_code, r.json()) == (200, {"saved": [hw.b2], "ignored": [hw.b1]})
    assert hw.client.get(HANDOUT).json()["answers"] == {str(hw.b1): "five", str(hw.b2): "while"}


def test_save_takes_the_run_from_the_students_class(hw):
    """A second class running the same lesson: each student's answer lands in their own class's
    run, though nothing in the request names one."""
    cid = classes.create(hw.tid, "3B")
    rid = runs.start(hw.tid, hw.lid, cid)
    other = TestClient(app)
    ben = students.add(cid, "Ben")
    other.headers["Authorization"] = f"Bearer {sessions.issue('student', ben)}"
    assert _save(other, (hw.b1, "ben", 1)).json()["saved"] == [hw.b1]
    assert _save(hw.client, (hw.b1, "aisha", 1)).json()["saved"] == [hw.b1]
    assert answers.student_view(rid, ben)["answers"] == {str(hw.b1): "ben"}
    assert answers.student_view(hw.rid, hw.sid)["answers"] == {str(hw.b1): "aisha"}
    assert answers.student_view(hw.rid, ben)["answers"] == {}


def test_save_client_must_be_8_to_64_url_safe_characters(hw):
    for good in ("a" * 8, "Az09-_xY", "x" * 64):
        assert _save(hw.client, (hw.b1, "for", 1), client=good).status_code == 200, good
    bad_clients = (
        "a" * 7, "x" * 65, "has space", "tab/aaaa", "tab.aaaa", "abcdefgh\n", "", 12345678, None,
    )
    for bad in bad_clients:
        assert _save(hw.client, (hw.b1, "for", 1), client=bad).status_code == 422, bad


def test_save_takes_at_most_100_items(hw):
    def many(n):
        return {"client": TAB, "answers": _items(*[(hw.b1, "x", i) for i in range(n)])}

    over = hw.client.post(SAVE, json=many(101))
    assert over.status_code == 422 and isinstance(over.json()["detail"], list)  # the body model
    at = hw.client.post(SAVE, json=many(100))
    assert at.status_code == 422 and "once" in at.json()["detail"]  # past the model: a repeat
    assert hw.client.post(SAVE, json={"client": TAB}).status_code == 422


def test_save_refuses_bad_items(hw):
    big = 2**63
    bad_items = [
        {"blank_id": hw.b1, "value": "x" * 201, "seq": 1},
        {"blank_id": hw.b1, "value": 5, "seq": 1},
        {"blank_id": hw.b1, "value": None, "seq": 1},
        {"blank_id": hw.b1, "value": "x", "seq": True},
        {"blank_id": hw.b1, "value": "x", "seq": "1"},
        {"blank_id": hw.b1, "value": "x", "seq": 1.5},
        {"blank_id": hw.b1, "value": "x", "seq": -1},
        {"blank_id": hw.b1, "value": "x", "seq": big},
        {"blank_id": True, "value": "x", "seq": 1},
        {"blank_id": str(hw.b1), "value": "x", "seq": 1},
        {"blank_id": big, "value": "x", "seq": 1},
        {"blank_id": hw.b1, "value": "x"},
    ]
    for item in bad_items:
        r = hw.client.post(SAVE, json={"client": TAB, "answers": [item]})
        assert r.status_code == 422, item
    r = hw.client.post(SAVE, json={"client": TAB, "answers": [bad_items[0]]})
    assert "200 characters" in r.json()["detail"]
    ok = _save(hw.client, (hw.b1, "x" * 200, 2**53))  # a JavaScript Date.now()-based seq fits
    assert ok.status_code == 200
    assert hw.client.get(HANDOUT).json()["answers"] == {str(hw.b1): "x" * 200}


def test_blank_of_another_lesson_is_422(hw):
    other = lessons.create(hw.tid, "Other")
    foreign_view = handouts.import_docx(hw.tid, other, two_blanks("if", "else"), "o.docx")
    foreign = foreign_view["blanks"][0]["id"]
    r = _save(hw.client, (hw.b1, "for", 1), (foreign, "if", 2))
    assert r.status_code == 422 and "isn't in this lesson's handout" in r.json()["detail"]
    assert hw.client.get(HANDOUT).json()["answers"] == {}


def test_save_just_after_release_is_kept(hw, clock):
    clock(0)
    answers.release(hw.rid)
    clock(9)
    r = _save(hw.client, (hw.b1, "for", 9))
    assert (r.status_code, r.json()) == (200, {"saved": [hw.b1], "ignored": []})
    clock(11)
    r = _save(hw.client, (hw.b1, "late", 11))
    assert (r.status_code, r.json()["detail"]) == (409, "Your teacher has released the answers")
    assert hw.client.get(HANDOUT).json()["answers"] == {str(hw.b1): "for"}


def test_save_just_after_the_run_ends_is_kept(hw, clock):
    clock(0)
    runs.end(hw.rid)
    clock(9)
    r = _save(hw.client, (hw.b1, "for", 9))
    assert (r.status_code, r.json()) == (200, {"saved": [hw.b1], "ignored": []})
    clock(11)
    r = _save(hw.client, (hw.b1, "late", 11))
    assert (r.status_code, r.json()["detail"]) == (409, NO_LIVE)  # no run takes writes any more
    assert answers.student_view(hw.rid, hw.sid)["answers"] == {str(hw.b1): "for"}


def test_save_for_a_class_that_never_ran_is_409(world, client):
    cid = classes.create(world.tid, "3B")
    ben = students.add(cid, "Ben")
    client.headers["Authorization"] = f"Bearer {sessions.issue('student', ben)}"
    r = client.post(SAVE, json={"client": TAB, "answers": []})
    assert (r.status_code, r.json()["detail"]) == (409, NO_LIVE)


# --- an interactive step: reports, saved state ---------------------------------------------------

REPORT = f"{BASE}/steps/report"
SAVE_STATE = f"{BASE}/steps/save"
LOAD_STATE = f"{BASE}/steps/load"
NOT_OPEN = "That step isn't open right now"


@pytest.fixture
def iw(interactive, client):
    """The interactive world with the class on the interactive; `client` is signed in as Aisha."""
    w = interactive
    w.sid = students.add(w.cid, "Aisha")
    client.headers["Authorization"] = f"Bearer {sessions.issue('student', w.sid)}"
    w.client = client
    runs.go_to(w.rid, 1)
    return w


def _state_row(w):
    from app import db

    c = db.connect()
    try:
        row = c.execute(
            "SELECT * FROM step_states WHERE run_id = ? AND student_id = ? AND step_id = ?",
            (w.rid, w.sid, w.iid),
        ).fetchone()
    finally:
        c.close()
    return None if row is None else dict(row)


def test_interactive_routes_require_a_student_token(iw, teacher_client):
    anon = TestClient(app)
    for path, body in ((REPORT, {"step_id": iw.iid}), (SAVE_STATE, {"step_id": iw.iid, "state": 1}),
                       (LOAD_STATE, {"step_id": iw.iid})):
        assert anon.post(path, json=body).status_code == 401, path
        assert teacher_client.post(path, json=body).status_code == 401, path


def test_report_answers_204_and_is_stored(iw):
    r = iw.client.post(REPORT, json={
        "step_id": iw.iid, "progress": 0.5, "score": {"points": 3, "max": 4},
        "events": [{"name": "tap", "data": {"x": 1}}, {"name": "tap"}], "dropped": 2,
        "seconds": 12,
    })
    assert (r.status_code, r.content) == (204, b"")
    row = _state_row(iw)
    assert (row["progress"], row["score"], row["max_score"], row["completed_at"]) == (0.5, 3, 4, None)
    assert (row["events"], row["dropped_events"], row["seconds"]) == (2, 2, 12)
    assert iw.client.post(REPORT, json={"step_id": iw.iid, "completed": True}).status_code == 204
    assert _state_row(iw)["progress"] == 1.0 and _state_row(iw)["completed_at"] is not None


def test_report_drops_bad_events_instead_of_refusing_the_report(iw):
    r = iw.client.post(REPORT, json={"step_id": iw.iid, "progress": 0.25, "events": [
        {"name": "n" * 65, "data": 1}, {"name": 5, "data": 1}, {"data": 1},
        {"name": "big", "data": "d" * 3000}, {"name": "ok", "data": 1},
    ]})
    assert r.status_code == 204
    row = _state_row(iw)
    assert (row["progress"], row["events"], row["dropped_events"]) == (0.25, 1, 4)


def test_a_lone_surrogate_never_answers_500(iw):
    raw = '{"step_id": %d, "events": [{"name": "\\ud800", "data": 1}, {"name": "x", "data": "\\udfff"}]}'
    r = iw.client.post(REPORT, content=raw % iw.iid, headers={"Content-Type": "application/json"})
    assert r.status_code == 204
    assert (_state_row(iw)["events"], _state_row(iw)["dropped_events"]) == (0, 2)
    raw = '{"step_id": %d, "state": "\\ud800"}'
    r = iw.client.post(SAVE_STATE, content=raw % iw.iid, headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_report_takes_at_most_50_events(iw):
    def events(n):
        return {"step_id": iw.iid, "events": [{"name": "e", "data": i} for i in range(n)]}

    assert iw.client.post(REPORT, json=events(51)).status_code == 422
    assert _state_row(iw) is None
    assert iw.client.post(REPORT, json=events(50)).status_code == 204


def test_report_seconds_are_0_to_120(iw):
    from app import db

    c = db.connect()
    try:
        before = c.execute(
            "SELECT last_activity_at FROM run_members WHERE run_id = ? AND student_id = ?",
            (iw.rid, iw.sid),
        ).fetchone()
    finally:
        c.close()
    assert before is None  # Aisha has not polled: no row, no activity
    assert iw.client.post(REPORT, json={"step_id": iw.iid, "seconds": 30}).status_code == 204
    assert _state_row(iw)["seconds"] == 30
    r = iw.client.post(REPORT, json={"step_id": iw.iid, "seconds": 500})
    assert r.status_code == 422 and "120" in r.json()["detail"]
    for bad in (-1, 121, True, "30", 1.5):
        assert iw.client.post(REPORT, json={"step_id": iw.iid, "seconds": bad}).status_code == 422
    assert _state_row(iw)["seconds"] == 30


@pytest.mark.parametrize("body", [
    {"progress": 1.5}, {"progress": -0.1}, {"progress": "0.5"}, {"progress": True},
    {"score": {"points": 1, "max": 0}}, {"score": {"points": 11, "max": 10}},
    {"score": {"points": 1}}, {"score": 7}, {"completed": "yes"}, {"completed": 1},
    {"dropped": -1}, {"dropped": True}, {"dropped": 10**7}, {"events": "x"},
])
def test_report_refuses_bad_figures(iw, body):
    assert iw.client.post(REPORT, json={"step_id": iw.iid, **body}).status_code == 422
    assert _state_row(iw) is None


def test_step_ids_are_checked(iw):
    from app import db

    other = lessons.create(iw.tid, "Other")
    with db.transaction() as conn:
        foreign = conn.execute(
            "INSERT INTO steps (lesson_id, position, type, title, settings_json, created_at)"
            " VALUES (?, 0, 'slides', 'X', '{}', ?)", (other, db.now())).lastrowid
    for path, extra in ((REPORT, {}), (SAVE_STATE, {"state": 1}), (LOAD_STATE, {})):
        r = iw.client.post(path, json={"step_id": foreign, **extra})
        assert (r.status_code, r.json()["detail"]) == (422, "That step isn't in this lesson"), path
        for bad in (True, str(iw.iid), 2**63, 0, None):
            assert iw.client.post(path, json={"step_id": bad, **extra}).status_code == 422, (path, bad)
        assert iw.client.post(path, json=extra).status_code == 422, path


def test_a_step_that_is_not_an_interactive_takes_no_writes(iw):
    from app import db

    slides_a, slides_b = iw.steps[0], iw.steps[2]
    runs.go_to(iw.rid, 0)  # slides A is open
    calls = ((REPORT, {"progress": 0.5, "events": [{"name": "tap", "data": 1}], "seconds": 5}),
             (SAVE_STATE, {"state": {"a": 1}}), (LOAD_STATE, {}))
    for step_id in (slides_a, slides_b):  # open, and locked: the type is checked first
        for path, extra in calls:
            r = iw.client.post(path, json={"step_id": step_id, **extra})
            assert (r.status_code, r.json()["detail"]) == (
                422, "That step doesn't take reports"), (path, step_id)
    c = db.connect()
    try:
        for table in ("step_states", "interactive_events"):
            assert c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    finally:
        c.close()
    runs.end(iw.rid)
    kept = [s for s in lessons.steps(iw.lid) if s["id"] != slides_a]
    saved = lessons.replace_steps(iw.tid, iw.lid, [
        {"id": s["id"], "type": s["type"], "title": s["title"], "settings": s["settings"]}
        for s in kept])
    assert [s["id"] for s in saved] == [iw.iid, slides_b]


def test_a_locked_step_answers_409(iw):
    runs.go_to(iw.rid, 0)
    for path, extra in ((REPORT, {"progress": 0.5}), (SAVE_STATE, {"state": 1}), (LOAD_STATE, {})):
        r = iw.client.post(path, json={"step_id": iw.iid, **extra})
        assert (r.status_code, r.json()["detail"]) == (409, NOT_OPEN), path
    assert _state_row(iw) is None


def test_the_step_just_left_takes_a_report_and_a_save(iw):
    runs.move(iw.rid, "next", expected=(1, 0))  # the teacher's Next: the interactive is in review
    assert iw.client.post(REPORT, json={"step_id": iw.iid, "progress": 0.8}).status_code == 204
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": {"done": [1, 2]}})
    assert r.status_code == 204
    assert iw.client.post(LOAD_STATE, json={"step_id": iw.iid}).json() == {"state": {"done": [1, 2]}}
    assert _state_row(iw)["progress"] == 0.8


def test_a_save_just_after_the_run_ends_is_kept(iw, clock):
    clock(0)
    runs.end(iw.rid)
    clock(9)
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": {"v": 9}})
    assert r.status_code == 204
    clock(11)
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": {"v": 11}})
    assert (r.status_code, r.json()["detail"]) == (409, NO_LIVE)
    for path in (REPORT, LOAD_STATE):
        r = iw.client.post(path, json={"step_id": iw.iid})
        assert (r.status_code, r.json()["detail"]) == (409, NO_LIVE), path
    assert _state_row(iw)["state_json"] == '{"v":9}'


def test_save_and_load(iw):
    r = iw.client.post(LOAD_STATE, json={"step_id": iw.iid})
    assert (r.status_code, r.json()) == (200, {"state": None})
    state = {"answers": ["a", 2, None, False], "page": 3}
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": state})
    assert (r.status_code, r.content) == (204, b"")
    assert iw.client.post(LOAD_STATE, json={"step_id": iw.iid}).json() == {"state": state}
    assert iw.client.post(SAVE_STATE, json={"step_id": iw.iid}).status_code == 422  # no state


def test_save_over_64_kb_answers_422(iw):
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": "x" * (64 * 1024 - 1)})
    assert (r.status_code, r.json()["detail"]) == (422, "Saved state is over 64 KB")
    assert iw.client.post(LOAD_STATE, json={"step_id": iw.iid}).json() == {"state": None}
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": "x" * (64 * 1024 - 2)})
    assert r.status_code == 204


def _nested(depth):
    value = []
    for _ in range(depth):
        value = [value]
    return value


@pytest.mark.parametrize("state", [10**20, -(2**63) - 1, _nested(300)], ids=["big", "small", "deep"])
def test_a_state_the_server_could_not_send_back_is_refused(iw, state):
    """What a page's JSON.stringify can send but the API's own JSON writer cannot answer with:
    refused on the way in, so the student's load never breaks."""
    r = iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": state})
    assert r.status_code == 422
    r = iw.client.post(LOAD_STATE, json={"step_id": iw.iid})
    assert (r.status_code, r.json()) == (200, {"state": None})


def test_event_data_the_server_could_not_send_back_is_dropped(iw):
    events = [{"name": "big", "data": {"n": 10**20}}, {"name": "deep", "data": _nested(300)},
              {"name": "ok", "data": {"n": 2**63 - 1}}]
    assert iw.client.post(REPORT, json={"step_id": iw.iid, "events": events}).status_code == 204
    assert (_state_row(iw)["events"], _state_row(iw)["dropped_events"]) == (1, 2)


def test_the_largest_state_that_fits_comes_back(iw):
    state = {"n": 2**63 - 1, "m": -(2**63), "deep": _nested(200)}
    assert iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": state}).status_code == 204
    assert iw.client.post(LOAD_STATE, json={"step_id": iw.iid}).json() == {"state": state}


def test_interactive_writes_take_the_run_from_the_students_class(iw):
    cid = classes.create(iw.tid, "3B")
    rid = runs.start(iw.tid, iw.lid, cid)
    runs.go_to(rid, 1)
    other = TestClient(app)
    ben = students.add(cid, "Ben")
    other.headers["Authorization"] = f"Bearer {sessions.issue('student', ben)}"
    assert other.post(SAVE_STATE, json={"step_id": iw.iid, "state": "ben"}).status_code == 204
    assert iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": "aisha"}).status_code == 204
    from app.services import step_states

    assert step_states.load(rid, ben, iw.iid) == "ben"
    assert step_states.load(iw.rid, iw.sid, iw.iid) == "aisha"
    assert step_states.load(iw.rid, ben, iw.iid) is None


def test_no_interactive_write_moves_a_revision(iw):
    first = _state(iw.client).json()
    run_rev, me_rev = first["run"]["rev"], first["me"]["rev"]
    iw.client.post(REPORT, json={"step_id": iw.iid, "progress": 0.5, "events": [{"name": "a"}]})
    iw.client.post(SAVE_STATE, json={"step_id": iw.iid, "state": 1})
    iw.client.post(LOAD_STATE, json={"step_id": iw.iid})
    again = _state(iw.client, run_rev=run_rev, me_rev=me_rev).json()
    assert "run" not in again and "me" not in again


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


IDS = {"class_id", "run_id", "student_id"}


def _field_names(schema, schemas: dict, seen: set[str]) -> Iterator[str]:
    """Every property name in a JSON schema, at any depth, following `$ref`s once each."""
    if not isinstance(schema, dict):
        return
    ref = schema.get("$ref")
    if ref is not None:
        name = ref.rsplit("/", 1)[-1]
        if name not in seen:
            seen.add(name)
            yield from _field_names(schemas[name], schemas, seen)
        return
    for name, sub in schema.get("properties", {}).items():
        yield name
        yield from _field_names(sub, schemas, seen)
    for key in ("items", "additionalProperties"):
        yield from _field_names(schema.get(key), schemas, seen)
    for key in ("anyOf", "allOf", "oneOf", "prefixItems"):
        for sub in schema.get(key, []):
            yield from _field_names(sub, schemas, seen)


def _id_fields(application) -> list[str]:
    """Every parameter (query, header, cookie) and request-body field, however deeply nested,
    named `class_id`, `run_id` or `student_id`, as "METHOD path where name"."""
    schemas = application.openapi().get("components", {}).get("schemas", {})
    found = []
    for path, method, op in _student_operations(application):
        where = f"{method.upper()} {path}"
        found += [
            f"{where} {p['in']} {p['name']}"
            for p in op.get("parameters", [])
            if p["in"] != "path" and p["name"] in IDS
        ]
        for media in op.get("requestBody", {}).get("content", {}).values():
            names = set(_field_names(media.get("schema"), schemas, set()))
            found += [f"{where} body {n}" for n in sorted(names & IDS)]
    return found


def _body_fields(application) -> set[str]:
    schemas = application.openapi().get("components", {}).get("schemas", {})
    return {
        n
        for _, _, op in _student_operations(application)
        for media in op.get("requestBody", {}).get("content", {}).values()
        for n in _field_names(media.get("schema"), schemas, set())
    }


def test_student_route_takes_no_ids():
    paths = {p for p, _, _ in _student_operations(app)}
    assert {
        f"{BASE}/state", f"{BASE}/move", f"{BASE}/opened", HANDOUT, SAVE,
        REPORT, SAVE_STATE, LOAD_STATE,
    } <= paths  # not a vacuous loop
    # the walk really reaches the bodies, nested models included
    assert {
        "position", "step_id", "client", "answers", "blank_id", "seq",
        "progress", "score", "points", "events", "name", "dropped", "seconds", "state",
    } <= _body_fields(app)
    assert _path_parameters(app) == PATH_PARAMETER_EXCEPTIONS
    assert _id_fields(app) == []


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


def test_the_query_and_body_check_can_fail():
    throwaway = FastAPI()
    r = APIRouter(prefix=BASE)

    class Inner(BaseModel):
        class_id: int

    class Flat(BaseModel):
        student_id: int
        value: str

    class Nested(BaseModel):
        items: list[Inner]

    class Optional_(BaseModel):
        inner: Inner | None = None

    class Fine(BaseModel):
        position: int

    @r.get("/by-query")
    def by_query(run_id: int): ...

    @r.post("/flat")
    def flat(body: Flat): ...

    @r.post("/nested")
    def nested(body: Nested): ...

    @r.post("/optional")
    def optional(body: Optional_): ...

    @r.post("/fine")
    def fine(body: Fine, run_rev: int = -1): ...

    throwaway.include_router(r)
    assert _id_fields(throwaway) == [
        f"GET {BASE}/by-query query run_id",
        f"POST {BASE}/flat body student_id",
        f"POST {BASE}/nested body class_id",
        f"POST {BASE}/optional body class_id",
    ]


def _count_connects(monkeypatch):
    from app import db

    real = db.connect
    calls = []

    def counting():
        calls.append(1)
        return real()

    monkeypatch.setattr(db, "connect", counting)
    return calls


def test_unchanged_poll_opens_at_most_two_connections(me, world, monkeypatch):
    first = _state(me).json()
    rr, mr = first["run"]["rev"], first["me"]["rev"]
    calls = _count_connects(monkeypatch)
    assert _state(me, rr, mr).status_code == 200  # heartbeat not due: reads only
    assert len(calls) <= 2, f"{len(calls)} connections for one unchanged poll"


def test_unchanged_poll_with_heartbeat_due_opens_at_most_two_connections(me, world, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app import db

    first = _state(me).json()
    rr, mr = first["run"]["rev"], first["me"]["rev"]
    later = datetime.now(UTC) + timedelta(seconds=6)
    db.set_clock(lambda: later.isoformat(timespec="milliseconds").replace("+00:00", "Z"))
    calls = _count_connects(monkeypatch)
    assert _state(me, rr, mr).status_code == 200
    assert len(calls) <= 2, f"{len(calls)} connections for one poll with a heartbeat"


def test_teacher_live_poll_opens_at_most_two_connections(client, world, monkeypatch):
    rid = world.rid
    login = client.post("/api/teacher/login", json={"username": "t1", "password": "pw"})
    client.headers["Authorization"] = f"Bearer {login.json()['token']}"
    first = client.get(f"/api/teacher/runs/{rid}/live")
    assert first.status_code == 200
    calls = _count_connects(monkeypatch)
    again = client.get(f"/api/teacher/runs/{rid}/live", params={"rev": first.json()["run"]["rev"]})
    assert again.status_code == 200
    assert len(calls) <= 2, f"{len(calls)} connections for one live poll"
