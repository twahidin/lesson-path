from datetime import timedelta

import pytest

from app import db
from app.modules import REGISTRY
from app.services import dashboard, members, runs, students


@pytest.fixture
def at(clock_at):
    """`at(seconds)` pins the clock `seconds` after a fixed base and returns that stamp."""
    base = clock_at(timedelta(0))
    from datetime import datetime

    t0 = datetime.fromisoformat(base)

    def go(seconds: float) -> str:
        stamp = (t0 + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        db.set_clock(lambda: stamp)
        return stamp

    return go


def _by_name(d):
    return {s["name"]: s for s in d["students"]}


def _blank(status):
    """A cell with nothing reported: what every slides step shows."""
    return {"status": status, "progress": None, "score": None, "max": None, "seconds": 0}


def test_roster_student_who_never_joined_is_listed_offline(world, at):
    at(0)
    students.add(world.cid, "bea")
    students.add(world.cid, "Aisha")
    students.add(world.cid, "Cleo")
    members.touch(world.rid, students.list_for(world.cid)[2]["id"])  # Cleo joins
    d = dashboard.live(world.rid)
    assert [s["name"] for s in d["students"]] == ["Aisha", "bea", "Cleo"]  # case-insensitive
    bea = _by_name(d)["bea"]
    step_ids = [s["id"] for s in d["steps"]]
    assert (bea["online"], bea["view_step"], bea["done"], bea["stuck"]) == (False, None, False, False)
    assert bea["steps"] == {str(i): _blank("not_started") for i in step_ids}
    assert (d["online"], d["of"]) == (1, 3)


def test_online_window_is_30_seconds(world, at):
    sid = students.add(world.cid, "Aisha")
    at(0)
    members.touch(world.rid, sid)
    at(30)
    assert dashboard.live(world.rid)["students"][0]["online"] is True
    assert dashboard.live(world.rid)["online"] == 1
    at(31)
    d = dashboard.live(world.rid)
    assert d["students"][0]["online"] is False and d["online"] == 0


def test_ended_run_reports_nobody_online_or_stuck(world, at):
    sid = students.add(world.cid, "Aisha")
    at(0)
    members.touch(world.rid, sid)
    runs.end(world.rid)
    d = dashboard.live(world.rid)
    assert d["students"][0]["online"] is False and d["students"][0]["stuck"] is False
    assert d["online"] == 0 and d["of"] == 1


def test_view_step_follows_stretch_position(world, at):
    a, b = students.add(world.cid, "Aisha"), students.add(world.cid, "Bo")
    at(0)
    members.touch(world.rid, a)
    members.touch(world.rid, b)
    assert _by_name(dashboard.live(world.rid))["Aisha"]["view_step"] == 0  # following the teacher
    runs.go_to(world.rid, 1)
    assert _by_name(dashboard.live(world.rid))["Aisha"]["view_step"] == 1
    runs.open_stretch(world.rid, 0, 1)
    members.move_self(world.rid, a, 1)
    d = _by_name(dashboard.live(world.rid))
    assert d["Aisha"]["view_step"] == 1 and d["Aisha"]["done"] is False
    assert d["Bo"]["view_step"] == 0  # no position of their own: the stretch's first step
    members.move_self(world.rid, a, 2)  # last + 1
    d = _by_name(dashboard.live(world.rid))
    assert d["Aisha"]["view_step"] == 2 and d["Aisha"]["done"] is True
    assert d["Aisha"]["stuck"] is False
    runs.close_stretch(world.rid, 0)
    assert _by_name(dashboard.live(world.rid))["Aisha"]["done"] is False  # done needs a stretch


def test_dashboard_uses_the_same_rule(with_steps, at):
    world = with_steps(7)
    a = students.add(world.cid, "Aisha")
    at(0)
    runs.open_stretch(world.rid, 4, 6)
    members.move_self(world.rid, a, 5)
    assert _by_name(dashboard.live(world.rid))["Aisha"]["view_step"] == 5
    runs.close_stretch(world.rid, 0)
    runs.open_stretch(world.rid, 2, 6)
    d = _by_name(dashboard.live(world.rid))["Aisha"]
    assert d["view_step"] == 2 and d["done"] is False


def test_slides_summary_counts_viewed(world, at):
    a, b, _c = (students.add(world.cid, n) for n in ("Aisha", "Bo", "Cy"))
    at(0)
    members.touch(world.rid, b)
    runs.open_stretch(world.rid, 0, 1)  # both steps are open to open
    ids = [s["id"] for s in dashboard.live(world.rid)["steps"]]
    members.opened(world.rid, a, ids[0])
    members.opened(world.rid, b, ids[0])
    members.opened(world.rid, a, ids[1])
    d = dashboard.live(world.rid)
    assert [s["summary"] for s in d["steps"]] == [{"viewed": 2, "of": 3}, {"viewed": 1, "of": 3}]
    assert d["steps"][0]["position"] == 0 and d["steps"][0]["type"] == "slides"
    assert d["steps"][0]["title"] == "A"
    aisha = _by_name(d)["Aisha"]
    assert aisha["steps"] == {str(ids[0]): _blank("opened"), str(ids[1]): _blank("opened")}
    assert _by_name(d)["Cy"]["steps"] == {
        str(ids[0]): _blank("not_started"), str(ids[1]): _blank("not_started")}


class _Probe:
    type = "probe"
    label = "Probe"
    tracks_activity = True
    stuck_needs_report = False

    def summary(self, cells, students):
        return {"n": len(cells), "statuses": [c["status"] for c in cells]}


@pytest.fixture
def probe_step(world, monkeypatch):
    monkeypatch.setitem(REGISTRY, "probe", _Probe())
    c = db.connect()
    try:
        c.execute(
            "INSERT INTO steps (lesson_id, position, type, title, settings_json, created_at)"
            " VALUES (?, 2, 'probe', 'Quiz', '{}', ?)",
            (world.lid, db.now()),
        )
    finally:
        c.close()


def _set_activity(rid, sid, stamp):
    c = db.connect()
    try:
        c.execute(
            "UPDATE run_members SET last_activity_at = ? WHERE run_id = ? AND student_id = ?",
            (stamp, rid, sid),
        )
    finally:
        c.close()


def test_stuck_needs_an_activity_tracking_module(world, at, probe_step):
    sid = students.add(world.cid, "Aisha")
    stamp = at(0)
    members.touch(world.rid, sid)
    _set_activity(world.rid, sid, stamp)
    runs.go_to(world.rid, 2)

    def stuck_at(seconds):
        at(seconds)
        members.touch(world.rid, sid)  # still online; touch never moves last_activity_at
        return dashboard.live(world.rid)["students"][0]["stuck"]

    assert stuck_at(299) is False
    assert stuck_at(300) is False  # strictly more than 300 s
    assert stuck_at(301) is True
    assert dashboard.live(world.rid)["steps"][2]["summary"] == {"n": 1, "statuses": ["not_started"]}

    # offline is never stuck
    at(301 + 31)
    assert dashboard.live(world.rid)["students"][0]["stuck"] is False

    # the same idleness on a slides step is never stuck
    runs.go_to(world.rid, 0)
    assert stuck_at(400) is False


def test_stuck_falls_back_to_joined_at(world, at, probe_step):
    sid = students.add(world.cid, "Aisha")
    at(0)
    members.touch(world.rid, sid)  # last_activity_at stays NULL
    runs.go_to(world.rid, 2)
    at(290)
    members.touch(world.rid, sid)
    assert dashboard.live(world.rid)["students"][0]["stuck"] is False
    at(301)
    members.touch(world.rid, sid)
    assert dashboard.live(world.rid)["students"][0]["stuck"] is True


def test_live_route_shape_and_rev(api_run):
    c, rid, rev = api_run
    r = c.get(f"/api/teacher/runs/{rid}/live?rev=-1")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"server_time", "run", "dashboard"}
    assert set(body["dashboard"]) == {"students", "steps", "online", "of", "notes"}
    assert set(body["dashboard"]["students"][0]) == {
        "id", "name", "online", "view_step", "done", "stuck", "steps", "notes"}
    assert set(body["dashboard"]["steps"][0]) == {"id", "position", "type", "title", "summary"}
    same = c.get(f"/api/teacher/runs/{rid}/live?rev={body['run']['rev']}").json()
    assert set(same) == {"server_time", "dashboard"}


def test_live_route_is_owned_and_answers_for_ended_runs(api_run, helper_client):
    c, rid, _ = api_run
    assert helper_client.get(f"/api/teacher/runs/{rid}/live?rev=-1").status_code == 404
    assert c.get("/api/teacher/runs/99999/live?rev=-1").status_code == 404
    c.post(f"/api/teacher/runs/{rid}/end")
    r = c.get(f"/api/teacher/runs/{rid}/live?rev=-1")
    assert r.status_code == 200 and r.json()["run"]["status"] == "ended"


def test_live_route_requires_sign_in(client):
    assert client.get("/api/teacher/runs/1/live?rev=-1").status_code == 401


@pytest.fixture
def api_run(teacher_client, tmp_path, fake_convert):
    from fixtures import make_pptx

    c = teacher_client
    lid = c.post("/api/teacher/lessons", json={"title": "Cells"}).json()["id"]
    p = tmp_path / "d.pptx"
    make_pptx.build(p, [(f"T{i}", f"n{i}") for i in range(1, 4)])
    with p.open("rb") as f:
        c.put(f"/api/teacher/lessons/{lid}/deck", files={"file": ("d.pptx", f, "application/octet-stream")})
    c.put(f"/api/teacher/lessons/{lid}/steps", json={"steps": [
        {"type": "slides", "title": "A", "settings": {"first": 1, "last": 3}}]})
    cid = c.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    students.add(cid, "Aisha")
    rid = c.post("/api/teacher/runs", json={"lesson_id": lid, "class_id": cid}).json()["id"]
    return c, rid, 0


def test_stuck_counts_from_last_activity_not_joining(world, at, probe_step):
    sid = students.add(world.cid, "Aisha")
    at(0)
    members.touch(world.rid, sid)
    runs.go_to(world.rid, 2)
    _set_activity(world.rid, sid, at(200))
    at(400)
    members.touch(world.rid, sid)
    assert dashboard.live(world.rid)["students"][0]["stuck"] is False  # 200 s idle, 400 s joined


# ---------------------------------------------------------------------------------------------
# Notes: how much of the handout each student has filled, and how much of it is right


def _write(rid, sid, blank_id, value, seq=1):
    from app.services import answers

    answers.save(rid, sid, "tab-aaaaaaaa", [(blank_id, value, seq)])


def test_no_handout_means_no_notes(world, at):
    at(0)
    students.add(world.cid, "Ana")
    d = dashboard.live(world.rid)
    assert d["notes"] is None
    assert d["students"][0]["notes"] is None


def test_notes_counts_right_wrong_and_empty(with_handout, at):
    from app.services import students as st

    w = with_handout()  # blanks: "for", "while"
    at(0)
    ana, ben = st.add(w.cid, "Ana"), st.add(w.cid, "Ben")
    st.add(w.cid, "Cy")  # on the roster, never answers
    b1, b2 = [b["id"] for b in w.handout["blanks"]]
    _write(w.rid, ana, b1, "  FOR ")  # right
    _write(w.rid, ana, b2, "whilst")  # wrong
    _write(w.rid, ben, b1, "   ")  # whitespace is stored empty: not filled
    _write(w.rid, ben, b2, "while")  # right
    d = dashboard.live(w.rid)
    by = _by_name(d)
    assert by["Ana"]["notes"] == {"filled": 2, "correct": 1}
    assert by["Ben"]["notes"] == {"filled": 1, "correct": 1}
    assert by["Cy"]["notes"] == {"filled": 0, "correct": 0}
    # 3 filled of 2 blanks x 3 students = 50%; 2 right of 3 filled = 67%
    assert d["notes"] == {"blanks": 2, "filled_pct": 50, "right_pct": 67}


def test_notes_right_pct_is_zero_when_nothing_is_filled(with_handout, at):
    w = with_handout()
    at(0)
    students.add(w.cid, "Ana")
    assert dashboard.live(w.rid)["notes"] == {"blanks": 2, "filled_pct": 0, "right_pct": 0}


def test_notes_follow_the_blanks_current_answers(with_handout, at):
    w = with_handout()
    at(0)
    sid = students.add(w.cid, "Ana")
    b1 = w.handout["blanks"][0]["id"]
    _write(w.rid, sid, b1, "loop")
    assert dashboard.live(w.rid)["students"][0]["notes"] == {"filled": 1, "correct": 0}
    c = db.connect()
    try:
        c.execute("UPDATE blanks SET answers_json = '[\"loop\"]' WHERE id = ?", (b1,))
    finally:
        c.close()
    assert dashboard.live(w.rid)["students"][0]["notes"] == {"filled": 1, "correct": 1}


def test_saving_an_answer_changes_the_notes_without_a_revision_bump(with_handout, at):
    from app.services import snapshot

    w = with_handout()
    at(0)
    sid = students.add(w.cid, "Ana")
    rev = snapshot.run(w.rid)["rev"]
    _write(w.rid, sid, w.handout["blanks"][0]["id"], "for")
    assert snapshot.run(w.rid)["rev"] == rev
    assert dashboard.live(w.rid)["students"][0]["notes"] == {"filled": 1, "correct": 1}


# ---------------------------------------------------------------------------------------------
# The interactive step: each student's cell, the class summary, and stuck


def _report(w, sid, **kw):
    from app.services import step_states

    args = {"progress": None, "score": None, "completed": False, "events": [], "dropped": 0,
            "seconds": 0}
    args.update(kw)
    step_states.report(w.rid, sid, w.iid, **args)


def _cell(d, name, step_id):
    return _by_name(d)[name]["steps"][str(step_id)]


def test_interactive_cells_follow_what_each_student_did(interactive, at):
    from app.services import step_states

    w = interactive
    at(0)
    names = ("Ana", "Ben", "Cy", "Di", "Ed", "Flo", "Gus", "Hal", "Ivy")
    ids = {n: students.add(w.cid, n) for n in names}
    runs.go_to(w.rid, 1)
    _report(w, ids["Ana"], progress=0.4, score=(3, 4), completed=True, seconds=95)
    _report(w, ids["Ben"], progress=0.5)
    step_states.save(w.rid, ids["Cy"], w.iid, {"a": 1})
    _report(w, ids["Di"], events=[("tap", {})])
    _report(w, ids["Ed"], score=(0, 10))
    members.opened(w.rid, ids["Flo"], w.iid)
    _report(w, ids["Gus"], progress=0.0)  # nothing done yet, and never marked opened
    _report(w, ids["Hal"], seconds=30)  # on screen, with no calls: opened and time spent
    d = dashboard.live(w.rid)
    assert _cell(d, "Ana", w.iid) == {
        "status": "done", "progress": 1.0, "score": 3, "max": 4, "seconds": 95}
    assert _cell(d, "Ben", w.iid) == {
        "status": "in_progress", "progress": 0.5, "score": None, "max": None, "seconds": 0}
    assert _cell(d, "Cy", w.iid)["status"] == "in_progress"  # saved state
    assert _cell(d, "Di", w.iid)["status"] == "in_progress"  # an event
    assert _cell(d, "Ed", w.iid) == {
        "status": "in_progress", "progress": None, "score": 0, "max": 10, "seconds": 0}
    assert _cell(d, "Flo", w.iid) == _blank("opened")
    assert _cell(d, "Gus", w.iid)["status"] == "not_started"
    assert _cell(d, "Hal", w.iid) == {
        "status": "opened", "progress": None, "score": None, "max": None, "seconds": 30}
    assert _cell(d, "Ivy", w.iid) == _blank("not_started")
    # a slides step beside it is untouched by the interactive's rows
    assert _cell(d, "Ana", w.steps[0]) == _blank("not_started")


def test_cells_are_per_run(interactive, at):
    w = interactive
    at(0)
    sid = students.add(w.cid, "Ana")
    runs.go_to(w.rid, 1)
    _report(w, sid, completed=True)
    runs.end(w.rid)
    w.rid = runs.start(w.tid, w.lid, w.cid)
    assert _cell(dashboard.live(w.rid), "Ana", w.iid) == _blank("not_started")


def test_interactive_summary_on_the_dashboard(interactive, at):
    w = interactive
    at(0)
    a, b, c = (students.add(w.cid, n) for n in ("Ana", "Ben", "Cy"))
    runs.go_to(w.rid, 1)
    _report(w, a, score=(7, 10), completed=True)
    _report(w, b, score=(1, 2))
    _report(w, c, progress=0.3)
    steps = dashboard.live(w.rid)["steps"]
    assert [s["type"] for s in steps] == ["slides", "interactive", "slides"]
    assert steps[1]["summary"] == {"done": 1, "of": 3, "mean_score_pct": 60}
    assert steps[0]["summary"] == {"viewed": 0, "of": 3}


def test_stuck_on_an_interactive_after_5_idle_minutes(interactive, at):
    w = interactive
    sid = students.add(w.cid, "Ana")
    at(0)
    members.touch(w.rid, sid)
    runs.go_to(w.rid, 1)
    _report(w, sid, progress=0.2)

    def stuck_at(seconds):
        at(seconds)
        members.touch(w.rid, sid)
        return dashboard.live(w.rid)["students"][0]["stuck"]

    assert stuck_at(300) is False
    assert stuck_at(301) is True
    at(301)
    _report(w, sid, seconds=30)  # time on screen alone is not activity
    assert dashboard.live(w.rid)["students"][0]["stuck"] is True
    _report(w, sid, progress=0.3)
    assert dashboard.live(w.rid)["students"][0]["stuck"] is False
    assert stuck_at(601) is False
    assert stuck_at(602) is True


# A page that makes no calls reports only its time on screen, which is not activity. Stuck on an
# interactive needs the page to have reported something else for that student in this run, or a
# working page's silence could not be told from a call-less page's (spec 8.3: it "still works").


def _online_on_the_interactive(w, at):
    sid = students.add(w.cid, "Ana")
    at(0)
    members.touch(w.rid, sid)
    runs.go_to(w.rid, 1)
    return sid


def _stuck(w, sid, at, seconds):
    at(seconds)
    members.touch(w.rid, sid)
    return dashboard.live(w.rid)["students"][0]["stuck"]


def test_a_page_that_makes_no_calls_never_flags_stuck(interactive, at):
    w = interactive
    sid = _online_on_the_interactive(w, at)
    assert _stuck(w, sid, at, 400) is False  # not even a row yet
    for t in (30, 60, 90, 600):
        at(t)
        _report(w, sid, seconds=30)
    assert _stuck(w, sid, at, 900) is False
    assert _cell(dashboard.live(w.rid), "Ana", w.iid)["status"] == "opened"


def test_a_page_whose_events_were_all_dropped_has_made_calls(interactive, at):
    w = interactive
    sid = _online_on_the_interactive(w, at)
    _report(w, sid, dropped=1, seconds=5)
    assert _stuck(w, sid, at, 300) is False
    assert _stuck(w, sid, at, 301) is True


def test_a_saved_state_counts_as_the_page_making_calls(interactive, at):
    from app.services import step_states

    w = interactive
    sid = _online_on_the_interactive(w, at)
    step_states.save(w.rid, sid, w.iid, {"a": 1})
    assert _stuck(w, sid, at, 301) is True


def test_calls_in_an_earlier_run_do_not_count(interactive, at):
    w = interactive
    sid = _online_on_the_interactive(w, at)
    _report(w, sid, progress=0.5)
    assert _stuck(w, sid, at, 301) is True
    runs.end(w.rid)
    w.rid = runs.start(w.tid, w.lid, w.cid)
    at(400)
    members.touch(w.rid, sid)
    runs.go_to(w.rid, 1)
    _report(w, sid, seconds=30)
    assert _stuck(w, sid, at, 1000) is False


def test_other_activity_does_not_flag_a_call_less_page(interactive, at):
    """`last_activity_at` moves for a step opened or a blank saved too, so it alone never says
    the page makes calls."""
    w = interactive
    sid = _online_on_the_interactive(w, at)
    members.opened(w.rid, sid, w.iid)  # moves last_activity_at
    _report(w, sid, seconds=30)
    assert _stuck(w, sid, at, 700) is False
