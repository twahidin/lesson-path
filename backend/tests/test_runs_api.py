import pytest


def base(rid):
    return f"/api/teacher/runs/{rid}"


@pytest.fixture
def api(teacher_client, tmp_path, fake_convert):
    from fixtures import make_pptx

    c = teacher_client
    lid = c.post("/api/teacher/lessons", json={"title": "Cells"}).json()["id"]
    p = tmp_path / "d.pptx"
    make_pptx.build(p, [(f"T{i}", f"note {i}") for i in range(1, 6)])
    with p.open("rb") as f:
        assert c.put(f"/api/teacher/lessons/{lid}/deck", files={"file": ("d.pptx", f, "application/octet-stream")}).status_code in (200, 202)
    r = c.put(f"/api/teacher/lessons/{lid}/steps", json={"steps": [
        {"type": "slides", "title": "A", "settings": {"first": 1, "last": 3}},
        {"type": "slides", "title": "B", "settings": {"first": 4, "last": 5}}]})
    assert r.status_code == 200, r.text
    cid = c.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    return c, lid, cid


def test_requires_sign_in(client):
    assert client.get("/api/teacher/runs").status_code == 401
    assert client.post("/api/teacher/runs", json={"lesson_id": 1, "class_id": 1}).status_code == 401


def test_full_flow(api):
    c, lid, cid = api
    r = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid})
    assert r.status_code == 201
    rid = r.json()["id"]
    live = c.get("/api/teacher/runs?live=1").json()
    assert [(x["id"], x["lesson_title"], x["class_name"]) for x in live] == [(rid, "Cells", "3A")]
    assert set(live[0]) == {"id", "lesson_id", "lesson_title", "class_id", "class_name", "started_at"}
    assert c.get("/api/teacher/classes").json()[0]["live_run_id"] == rid

    r = c.post(f"{base(rid)}/move", json={"direction": "next", "expected_step": 0, "expected_slide": 0})
    run = r.json()["run"]
    assert (run["current_step"], run["current_slide"], run["status"], run["title"]) == (0, 1, "live", "Cells")
    assert len(run["slides"]) == 5 and set(run["slides"][0]) == {"image", "thumb"}
    assert run["stretch"] is None and run["timer"] is None and len(run["steps"]) == 2

    r = c.post(f"{base(rid)}/goto", json={"step": 1})
    assert (r.json()["run"]["current_step"], r.json()["run"]["current_slide"]) == (1, 3)
    r = c.post(f"{base(rid)}/goto", json={"step": 0, "slide": 2})
    assert r.json()["run"]["current_slide"] == 2

    r = c.post(f"{base(rid)}/stretch", json={"first": 0, "last": 1})
    assert r.json()["run"]["stretch"] == {"first": 0, "last": 1}
    r = c.post(f"{base(rid)}/stretch/close", json={})
    assert r.json()["run"]["stretch"] is None and r.json()["run"]["current_step"] == 1

    r = c.post(f"{base(rid)}/timer", json={"seconds": 300})
    assert r.json()["run"]["timer"]["label"] == "Timer"
    r = c.post(f"{base(rid)}/timer/extend", json={"seconds": 120})
    assert r.json()["run"]["timer"]["ends_at"]
    r = c.delete(f"{base(rid)}/timer")
    assert r.status_code == 200 and r.json()["run"]["timer"] is None

    r = c.post(f"{base(rid)}/end")
    assert r.json()["run"]["status"] == "ended"
    assert c.get("/api/teacher/runs?live=1").json() == []
    assert [x["id"] for x in c.get("/api/teacher/runs").json()] == [rid]
    assert c.post(f"{base(rid)}/reopen").json()["run"]["status"] == "live"


def test_notes_are_teacher_only_and_pair_with_slides(api):
    c, lid, cid = api
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    notes = c.get(f"{base(rid)}/notes").json()
    assert [n["position"] for n in notes] == [1, 2, 3, 4, 5]
    assert set(notes[0]) == {"position", "notes"} and notes[0]["notes"]
    snap = c.post(f"{base(rid)}/goto", json={"step": 0}).json()["run"]
    assert "notes" not in str(snap)


def test_refusals_are_409_and_bad_values_422(api):
    c, lid, cid = api
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    r = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid})
    assert (r.status_code, r.json()["detail"]) == (409, "3A already has a live lesson")
    r = c.post(f"{base(rid)}/move", json={"direction": "next", "expected_step": 1, "expected_slide": 1})
    assert (r.status_code, r.json()["detail"]) == (409, "The lesson has already moved on")
    assert c.post(f"{base(rid)}/stretch/close", json={}).status_code == 409
    assert c.post(f"{base(rid)}/move", json={"direction": "sideways", "expected_step": 0, "expected_slide": 0}).status_code == 422
    assert c.post(f"{base(rid)}/goto", json={"step": 9}).status_code == 422
    assert c.post(f"{base(rid)}/stretch", json={"first": 1, "last": 0}).status_code == 422
    assert c.post(f"{base(rid)}/timer", json={"seconds": 3}).status_code == 422
    assert c.post(f"{base(rid)}/timer/extend", json={"seconds": 99999}).status_code == 422
    assert c.put(f"/api/teacher/lessons/{lid}/steps", json={"steps": []}).status_code == 409


def test_release_answers_the_run_once(api):
    c, lid, cid = api
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    before = c.get(f"{base(rid)}/live").json()["run"]
    assert before["answers_released"] is False
    r = c.post(f"{base(rid)}/release")
    assert r.status_code == 200
    run = r.json()["run"]
    assert run["answers_released"] is True and run["rev"] == before["rev"] + 1
    again = c.post(f"{base(rid)}/release").json()["run"]
    assert again["answers_released"] is True and again["rev"] == run["rev"]  # no second bump


def test_release_works_on_an_ended_run(api):
    c, lid, cid = api
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    c.post(f"{base(rid)}/end")
    r = c.post(f"{base(rid)}/release")
    assert r.status_code == 200
    assert (r.json()["run"]["status"], r.json()["run"]["answers_released"]) == ("ended", True)


def test_other_teachers_ids_are_404(api, helper_client):
    c, lid, cid = api
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    h = helper_client
    assert h.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).status_code == 404
    hc = h.post("/api/teacher/classes", json={"name": "9Z"}).json()["id"]
    assert h.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": hc}).status_code == 404
    assert c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": hc}).status_code == 404
    assert h.get(f"{base(rid)}/notes").status_code == 404
    calls = [
        ("post", "/move", {"direction": "next", "expected_step": 0, "expected_slide": 0}),
        ("post", "/goto", {"step": 0}), ("post", "/stretch", {"first": 0, "last": 1}),
        ("post", "/stretch/close", {}), ("post", "/timer", {"seconds": 60}),
        ("post", "/timer/extend", {"seconds": 60}), ("delete", "/timer", None),
        ("post", "/end", None), ("post", "/reopen", None), ("post", "/release", None),
    ]
    for method, path, body in calls:
        kw = {} if body is None else {"json": body}
        assert getattr(h, method)(base(rid) + path, **kw).status_code == 404, path
    assert h.get("/api/teacher/runs").json() == []
    assert c.get(f"{base(rid)}/notes").status_code == 200


def test_handout_detail_route(api, helper_client):
    from docx_fixtures import two_blanks

    c, lid, cid = api
    r = c.put(
        f"/api/teacher/lessons/{lid}/handout",
        files={"file": ("l.docx", two_blanks(), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    r = c.get(f"{base(rid)}/handout")
    assert r.status_code == 200
    body = r.json()
    assert body["released"] is False
    assert [b["answers"] for b in body["blanks"]] == [["for"], ["while"]]
    assert helper_client.get(f"{base(rid)}/handout").status_code == 404
    assert c.get("/api/teacher/runs/99999/handout").status_code == 404


def test_handout_detail_route_404_when_the_lesson_has_no_handout(api):
    c, lid, cid = api
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    assert c.get(f"{base(rid)}/handout").status_code == 404


# --- the interactive's detail -------------------------------------------------------------------


@pytest.fixture
def idetail(interactive):
    """The interactive world, its owner `t1` signed in, Aisha in the class with some work."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import runs, step_states, students

    w = interactive
    w.sid = students.add(w.cid, "Aisha")
    runs.go_to(w.rid, 1)
    step_states.report(w.rid, w.sid, w.iid, progress=0.5, score=(3, 4), completed=False,
                       events=[("a", {"x": 1}), ("b", None)], dropped=0, seconds=5)
    c = TestClient(app)
    token = c.post("/api/teacher/login", json={"username": "t1", "password": "pw"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {token}"
    w.c = c
    return w


def test_step_detail_route(idetail):
    w = idetail
    r = w.c.get(f"{base(w.rid)}/steps/{w.iid}")
    assert r.status_code == 200
    body = r.json()
    assert body["type"] == "interactive"
    d = body["detail"]
    assert set(d) == {"students", "done", "of", "mean_score_pct", "events_by_name"}
    assert (d["done"], d["of"], d["mean_score_pct"]) == (0, 1, 75)
    assert d["students"][0]["name"] == "Aisha" and d["students"][0]["last_event"]["name"] == "b"
    assert d["events_by_name"] == [{"name": "a", "count": 1}, {"name": "b", "count": 1}]


def test_student_events_route_is_newest_first(idetail):
    w = idetail
    r = w.c.get(f"{base(w.rid)}/steps/{w.iid}/students/{w.sid}/events")
    assert r.status_code == 200
    assert [(e["name"], e["data"]) for e in r.json()["events"]] == [("b", None), ("a", {"x": 1})]


def test_detail_routes_are_404_for_another_teachers_run(idetail, helper_client):
    w = idetail
    for path in (f"/steps/{w.iid}", f"/steps/{w.iid}/students/{w.sid}/events"):
        assert helper_client.get(base(w.rid) + path).status_code == 404, path
        assert w.c.get(base(w.rid) + path).status_code == 200, path
    assert w.c.get(f"{base(99999)}/steps/{w.iid}").status_code == 404


def test_detail_routes_404_for_a_step_or_student_that_does_not_fit(idetail):
    w = idetail
    assert w.c.get(f"{base(w.rid)}/steps/99999").status_code == 404
    assert w.c.get(f"{base(w.rid)}/steps/{w.iid}/students/99999/events").status_code == 404
    assert w.c.get(f"{base(w.rid)}/steps/99999/students/{w.sid}/events").status_code == 404


def test_a_step_type_with_no_detail_answers_404(idetail):
    w = idetail
    slides = w.steps[0]
    assert w.c.get(f"{base(w.rid)}/steps/{slides}").status_code == 404
    assert w.c.get(f"{base(w.rid)}/steps/{slides}/students/{w.sid}/events").status_code == 404


def test_a_student_of_another_class_is_404(idetail):
    from app.services import classes, students

    w = idetail
    other = classes.create(w.tid, "9Z")
    stranger = students.add(other, "Zed")
    assert w.c.get(f"{base(w.rid)}/steps/{w.iid}/students/{stranger}/events").status_code == 404


def test_detail_routes_require_sign_in(idetail, client):
    assert client.get(f"{base(idetail.rid)}/steps/{idetail.iid}").status_code == 401
