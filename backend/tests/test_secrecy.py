"""Answer secrecy. Before the teacher releases a run's answers, nothing a student's device
receives carries an accepted answer or a right/wrong, and nothing the teacher's console polls
carries an accepted answer. The run snapshot never carries one, even after release: it is
shared, cached and sent to every device. Only the student's own handout, once released, does.

Every response is searched as raw text, case-folded, so an answer cannot hide in a key, a
nested block or a differently cased copy. The lesson has an interactive step too, so its routes
(the page itself, report, save and load) are searched the same way."""

from fastapi.testclient import TestClient

from app.main import app
from app.services import classes, lessons, students
from docx_fixtures import two_blanks

SECRETS = ("zebracorn", "quokkaline")
RIGHT_OR_WRONG = ('"results"', '"correct"', '"accepted"')
S = "/api/student"


def _check(label, r, status, *present, student=True):
    """`r` answered `status`, really carries each of `present` (so a check of it is not vacuous),
    and holds no answer; a student's response holds no right/wrong either."""
    assert r.status_code == status, (label, r.status_code, r.text)
    raw = r.text.casefold()
    for marker in present:
        assert marker in raw, (label, marker)
    for secret in SECRETS:
        assert secret not in raw, (label, secret)
    if student:
        for key in RIGHT_OR_WRONG:
            assert key not in raw, (label, key)


def _interactive_routes(student, w, phase):
    """Every route an interactive's frame reaches, as a student on the open interactive."""
    sid = w.iid
    r = student.post(f"{S}/steps/report", json={
        "step_id": sid, "progress": 0.5, "score": {"points": 1, "max": 2},
        "events": [{"name": "tap", "data": {"x": 1}}], "seconds": 3,
    })
    _check(f"report {phase}", r, 204)
    r = student.post(f"{S}/steps/save", json={"step_id": sid, "state": {"angle": phase}})
    _check(f"save {phase}", r, 204)
    r = student.post(f"{S}/steps/load", json={"step_id": sid})
    _check(f"load {phase}", r, 200, '"state"', f'"angle":"{phase}"')
    # the page itself: no token (a frame cannot send one), the hash is the capability
    r = TestClient(app).get(f"/api/interactives/{w.sha}")
    _check(f"interactive page {phase}", r, 200, "drag the arm", "tlp-runtime")


def test_answers_stay_secret_until_release(interactive, with_handout):
    w = with_handout(two_blanks("zebracorn", "quokkaline"))
    assert [s["type"] for s in lessons.steps(w.lid)] == ["slides", "interactive", "slides"]
    # the answers really are in the handout, so their absence below means something
    accepted = sorted(a for b in w.handout["blanks"] for a in b["answers"])
    assert accepted == ["quokkaline", "zebracorn"]
    rid = w.rid
    aisha = students.add(w.cid, "Aisha")
    steps = [s["id"] for s in lessons.steps(w.lid)]

    teacher = TestClient(app)
    r = teacher.post("/api/teacher/login", json={"username": "t1", "password": "pw"})
    assert r.status_code == 200
    teacher.headers["Authorization"] = f"Bearer {r.json()['token']}"

    # the student signs in through the real routes
    student = TestClient(app)
    code = classes.get_owned(w.tid, w.cid)["code"]
    pin = next(s["pin"] for s in students.list_for(w.cid) if s["id"] == aisha)
    _check("class lookup", student.post("/api/signin/class", json={"code": code}), 200, "aisha")
    r = student.post("/api/signin", json={"code": code, "student_id": aisha, "pin": pin})
    _check("sign in", r, 200, '"token"')
    student.headers["Authorization"] = f"Bearer {r.json()['token']}"

    # --- before release -----------------------------------------------------------------------
    r = student.get(f"{S}/state")
    _check("first poll", r, 200, '"server_time"', '"run"', '"handout"', '"answers_released"')
    run_rev = r.json()["run"]["rev"]
    assert r.json()["run"]["handout"] == {"version": 1}

    r = student.get(f"{S}/handout")
    _check("handout", r, 200, '"sections"', '"blanks"', '"blocks"', "counting loops")
    b1, b2 = [b["id"] for b in r.json()["blanks"]]

    r = student.post(
        f"{S}/handout/answers",
        json={"client": "tab-aaaaaaaa", "answers": [
            {"blank_id": b1, "value": "wrong", "seq": 1},
            {"blank_id": b2, "value": "", "seq": 2},
        ]},
    )
    _check("save", r, 200, '"saved"')
    assert r.json() == {"saved": [b1, b2], "ignored": []}
    _check("handout again", student.get(f"{S}/handout"), 200, '"wrong"')

    r = teacher.post(f"/api/teacher/runs/{rid}/stretch", json={"first": 0, "last": 1})
    _check("teacher opens a stretch", r, 200, '"stretch"', student=False)

    r = student.get(f"{S}/state", params={"run_rev": run_rev, "me_rev": 0})
    _check("poll after the stretch", r, 200, '"run"', '"stretch"')
    _check("move", student.post(f"{S}/move", json={"position": 1}), 200, '"me"')
    r = student.post(f"{S}/opened", json={"step_id": steps[1]})
    _check("open a step", r, 204)
    r = student.get(f"{S}/state", params={"run_rev": run_rev + 1, "me_rev": 1})
    _check("poll after the moves", r, 200, '"me"', '"opened"')
    r = student.get(f"{S}/state", params={"run_rev": run_rev + 1, "me_rev": 2})
    _check("an unchanged poll", r, 200, '"server_time"')
    assert "run" not in r.json() and "me" not in r.json()
    _interactive_routes(student, w, "before")

    r = teacher.get(f"/api/teacher/runs/{rid}/live")
    _check("teacher poll", r, 200, '"run"', '"dashboard"', "aisha", student=False)
    live_rev = r.json()["run"]["rev"]
    r = teacher.get(f"/api/teacher/runs/{rid}/live", params={"rev": live_rev})
    _check("teacher's unchanged poll", r, 200, '"dashboard"', student=False)

    # --- release ------------------------------------------------------------------------------
    r = teacher.post(f"/api/teacher/runs/{rid}/release")
    _check("release", r, 200, '"answers_released":true', student=False)

    # the snapshot still carries no answer: it goes to every device
    r = student.get(f"{S}/state", params={"run_rev": live_rev})
    _check("poll after release", r, 200, '"answers_released":true')
    r = teacher.get(f"/api/teacher/runs/{rid}/live")
    _check("teacher poll after release", r, 200, '"answers_released":true', student=False)
    _interactive_routes(student, w, "after")

    # only the student's own handout carries them now
    r = student.get(f"{S}/handout")
    assert r.status_code == 200
    body = r.json()
    assert body["released"] is True and body["answers"] == {str(b1): "wrong", str(b2): ""}
    assert body["results"] == {
        str(b1): {"correct": False, "accepted": ["zebracorn"]},
        str(b2): {"correct": False, "accepted": ["quokkaline"]},
    }
    for secret in SECRETS:
        assert secret in r.text
