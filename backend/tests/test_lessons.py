import pytest

from app import db
from app.core.errors import Blocked
from app.services import decks, lessons, teachers
from fixtures import make_pptx

pytestmark = pytest.mark.usefixtures("fake_convert")


def _deck(tmp_path, tid, lid, n):
    p = tmp_path / f"d{n}.pptx"
    make_pptx.build(p, [(f"T{i}", "") for i in range(1, n + 1)])
    decks.begin(tid, lid, p)


@pytest.fixture
def tl(tmp_path):
    tid = teachers.create("t1", "pw")
    lid = lessons.create(tid, "  Cells  ")
    _deck(tmp_path, tid, lid, 10)
    return tid, lid, tmp_path


def _slides(first, last, **kw):
    return {"type": "slides", "title": "", "settings": {"first": first, "last": last}, **kw}


def test_titles_are_trimmed_and_bounded():
    tid = teachers.create("t1", "pw")
    lid = lessons.create(tid, "  Cells  ")
    assert lessons.get_owned(tid, lid)["title"] == "Cells"
    for bad in ("", "   ", "x" * 81):
        with pytest.raises(ValueError):
            lessons.create(tid, bad)
    lessons.rename(tid, lid, "x" * 80)
    with pytest.raises(ValueError):
        lessons.rename(tid, lid, "")


def test_replace_steps_keeps_ids_and_order(tl):
    tid, lid, _ = tl
    a, b = lessons.replace_steps(tid, lid, [_slides(1, 4, title="A"), _slides(5, 10, title="B")])
    assert (a["position"], b["position"]) == (0, 1)
    swapped = lessons.replace_steps(tid, lid, [
        {"id": b["id"], **_slides(5, 10, title="B")},
        {"id": a["id"], **_slides(1, 3, title="A2")},
        _slides(4, 4),
    ])
    assert [s["id"] for s in swapped[:2]] == [b["id"], a["id"]]
    assert [s["title"] for s in swapped] == ["B", "A2", ""]
    assert swapped[1]["settings"] == {"first": 1, "last": 3}
    assert lessons.steps(lid) == swapped
    kept = lessons.replace_steps(tid, lid, [{"id": a["id"], **_slides(1, 2)}])
    assert [s["id"] for s in kept] == [a["id"]]


def test_replace_steps_rejects_unknown_type(tl):
    tid, lid, _ = tl
    with pytest.raises(lessons.StepInvalid) as e:
        lessons.replace_steps(tid, lid, [_slides(1, 2), {"type": "quiz", "title": "", "settings": {}}])
    assert (e.value.index, e.value.message) == (1, "Unknown step type")
    assert lessons.steps(lid) == []  # nothing was written


def test_replace_steps_is_all_or_nothing(tl):
    tid, lid, _ = tl
    keep = lessons.replace_steps(tid, lid, [_slides(1, 2)])
    with pytest.raises(lessons.StepInvalid) as e:
        lessons.replace_steps(tid, lid, [_slides(3, 4), _slides(9, 11)])
    assert e.value.index == 1
    assert lessons.steps(lid) == keep


def test_replace_steps_rejects_foreign_and_duplicate_ids(tl):
    tid, lid, tmp = tl
    other = lessons.create(tid, "Other")
    _deck(tmp, tid, other, 5)
    (theirs,) = lessons.replace_steps(tid, other, [_slides(1, 2)])
    with pytest.raises(lessons.StepInvalid) as e:
        lessons.replace_steps(tid, lid, [{"id": theirs["id"], **_slides(1, 2)}])
    assert e.value.index == 0
    (mine,) = lessons.replace_steps(tid, lid, [_slides(1, 2)])
    with pytest.raises(lessons.StepInvalid):
        lessons.replace_steps(tid, lid, [{"id": mine["id"], **_slides(1, 2)}] * 2)
    assert [s["id"] for s in lessons.steps(other)] == [theirs["id"]]


def test_step_title_may_be_empty_but_not_over_80(tl):
    tid, lid, _ = tl
    assert lessons.replace_steps(tid, lid, [_slides(1, 2, title="  ")])[0]["title"] == ""
    with pytest.raises(lessons.StepInvalid):
        lessons.replace_steps(tid, lid, [_slides(1, 2, title="x" * 81)])


def test_replace_steps_needs_a_ready_deck(tmp_path):
    tid = teachers.create("t1", "pw")
    lid = lessons.create(tid, "L")
    with pytest.raises(lessons.StepInvalid, match="Upload the slides first"):
        lessons.replace_steps(tid, lid, [_slides(1, 1)])


def test_reupload_with_fewer_slides_reports_problem(tl):
    tid, lid, tmp = tl
    lessons.replace_steps(tid, lid, [_slides(1, 8), _slides(9, 10)])
    assert lessons.problems(lid) == []
    _deck(tmp, tid, lid, 8)
    assert lessons.problems(lid) == ["Step 2 shows slides 9–10, but the deck has 8"]


def test_problem_when_deck_is_not_ready(tl):
    tid, lid, _ = tl
    lessons.replace_steps(tid, lid, [_slides(1, 2)])
    with db.transaction() as conn:
        conn.execute("UPDATE decks SET status = 'converting'")
    assert lessons.problems(lid) == ["Step 1 shows slides, but the deck isn't ready"]


def test_delete_cascades_but_leaves_files(tl):
    tid, lid, _ = tl
    lessons.replace_steps(tid, lid, [_slides(1, 2)])
    lessons.delete(tid, lid)
    conn = db.connect()
    try:
        for t in ("lessons", "decks", "slides", "steps"):
            assert conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] > 0
    finally:
        conn.close()
    with pytest.raises(LookupError):
        lessons.get_owned(tid, lid)


def test_other_teachers_lesson_is_a_lookup_error(tl):
    _, lid, _ = tl
    other = teachers.create("t2", "pw")
    with pytest.raises(LookupError):
        lessons.get_owned(other, lid)
    with pytest.raises(LookupError):
        lessons.rename(other, lid, "x")
    with pytest.raises(LookupError):
        lessons.delete(other, lid)
    with pytest.raises(LookupError):
        lessons.replace_steps(other, lid, [])


@pytest.mark.parametrize("item, message", [
    ({"type": "slides", "title": "", "settings": "x"}, "needs its slide range"),
    ({"type": "slides", "title": "", "settings": [1]}, "needs its slide range"),
    ({"type": "slides", "title": "", "settings": None}, "needs its slide range"),
    ({"id": [1], "type": "slides", "title": "", "settings": {"first": 1, "last": 2}}, "isn't part of this lesson"),
    ({"id": True, "type": "slides", "title": "", "settings": {"first": 1, "last": 2}}, "isn't part of this lesson"),
    ({"id": "1", "type": "slides", "title": "", "settings": {"first": 1, "last": 2}}, "isn't part of this lesson"),
    ({"type": ["slides"], "title": "", "settings": {}}, "Unknown step type"),
    ({"type": None, "title": "", "settings": {}}, "Unknown step type"),
    ({"type": "slides", "title": 5, "settings": {"first": 1, "last": 2}}, "title"),
    ({"type": "slides", "title": ["a"], "settings": {"first": 1, "last": 2}}, "title"),
    ({"type": "slides", "title": "", "settings": {"first": 2.5, "last": 4}}, "first and last"),
    ({"type": "slides", "title": "", "settings": {"first": "1", "last": 4}}, "first and last"),
])
def test_malformed_step_items_are_422_not_500(tl, item, message):
    tid, lid, _ = tl
    with pytest.raises(lessons.StepInvalid) as e:
        lessons.replace_steps(tid, lid, [_slides(1, 2), item])
    assert e.value.index == 1 and message in e.value.message
    assert lessons.steps(lid) == []


def test_missing_or_null_title_is_empty_and_a_non_dict_item_is_rejected(tl):
    tid, lid, _ = tl
    out = lessons.replace_steps(tid, lid, [
        {"type": "slides", "settings": {"first": 1, "last": 2}},
        {"type": "slides", "title": None, "settings": {"first": 1, "last": 2}},
    ])
    assert [s["title"] for s in out] == ["", ""]
    with pytest.raises(lessons.StepInvalid):
        lessons.replace_steps(tid, lid, ["nope"])


# --- interactive steps, and steps that hold students' work ---------------------------------------

WORK_REMOVED = "Step 2 has students' work from an earlier lesson, so it can't be removed"
WORK_RETYPED = "Step 2 has students' work from an earlier lesson, so its type can't be changed"


def _interactive(sha, title="Angles", name="angles.html", **kw):
    return {"type": "interactive", "title": title, "settings": {"file": sha, "name": name}, **kw}


def test_an_interactive_step_needs_an_html_file(tl):
    from app.services import files

    tid, lid, _ = tl
    page = files.put(b"<p>hi</p>", "text/html")
    picture = files.put(b"\x89PNG not really", "image/png")
    with pytest.raises(lessons.StepInvalid) as e:
        lessons.replace_steps(tid, lid, [_slides(1, 2), _interactive(picture)])
    assert (e.value.index, e.value.message) == (1, "Upload the interactive's HTML file")
    (step,) = lessons.replace_steps(tid, lid, [_interactive(page)])
    assert (step["type"], step["settings"]) == ("interactive", {"file": page, "name": "angles.html"})
    assert lessons.problems(lid) == []


def test_an_interactive_whose_file_row_is_gone_is_a_problem(tl):
    from app.services import files

    tid, lid, _ = tl
    page = files.put(b"<p>hi</p>", "text/html")
    lessons.replace_steps(tid, lid, [_slides(1, 2), _interactive(page)])
    with db.transaction() as conn:
        conn.execute("DELETE FROM files WHERE sha = ?", (page,))
    assert lessons.problems(lid) == ["Step 2's interactive file is missing"]


@pytest.fixture
def worked(interactive):
    """The interactive world after Aisha reported on the interactive (a `step_states` row and an
    `interactive_events` row), with the run ended so the lesson can be edited."""
    from app.services import runs, step_states, students

    w = interactive
    sid = students.add(w.cid, "Aisha")
    runs.go_to(w.rid, 1)
    step_states.report(w.rid, sid, w.iid, progress=0.5, score=None, completed=False,
                       events=[("tap", {"x": 1})], dropped=0, seconds=3)
    runs.end(w.rid)
    return w


def _count(table):
    conn = db.connect()
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def _keep(w, *, interactive=None):
    """The world's three steps sent back unchanged, by id; `interactive` replaces the middle."""
    a, i, b = lessons.steps(w.lid)
    mid = interactive if interactive is not None else {
        "id": i["id"], "type": i["type"], "title": i["title"], "settings": i["settings"]}
    return [
        {"id": a["id"], "type": "slides", "title": "A", "settings": a["settings"]},
        mid,
        {"id": b["id"], "type": "slides", "title": "B", "settings": b["settings"]},
    ]


def test_a_step_with_work_cannot_be_removed(worked):
    before = lessons.steps(worked.lid)
    a, _, b = _keep(worked)
    with pytest.raises(Blocked, match=WORK_REMOVED):
        lessons.replace_steps(worked.tid, worked.lid, [a, b])
    assert lessons.steps(worked.lid) == before


def test_a_step_with_only_events_cannot_be_removed(worked):
    with db.transaction() as conn:
        conn.execute("DELETE FROM step_states")
    assert _count("interactive_events") == 1
    a, _, b = _keep(worked)
    with pytest.raises(Blocked, match=WORK_REMOVED):
        lessons.replace_steps(worked.tid, worked.lid, [a, b])


def test_a_step_with_only_state_cannot_be_removed(worked):
    with db.transaction() as conn:
        conn.execute("DELETE FROM interactive_events")
    assert _count("step_states") == 1
    a, _, b = _keep(worked)
    with pytest.raises(Blocked, match=WORK_REMOVED):
        lessons.replace_steps(worked.tid, worked.lid, [a, b])


def test_a_step_with_work_keeps_its_type(worked):
    before = lessons.steps(worked.lid)
    steps = _keep(worked)
    steps[1] = {"id": worked.iid, "type": "slides", "title": "", "settings": {"first": 1, "last": 1}}
    with pytest.raises(Blocked, match=WORK_RETYPED):
        lessons.replace_steps(worked.tid, worked.lid, steps)
    assert lessons.steps(worked.lid) == before


def test_a_step_with_work_may_move_be_renamed_and_take_a_new_file(worked):
    from app.services import files

    fixed = files.put(b"<p>fixed</p>", "text/html")
    a, _, b = _keep(worked)
    mid = _interactive(fixed, title="Angles, fixed", name="angles-2.html", id=worked.iid)
    saved = lessons.replace_steps(worked.tid, worked.lid, [mid, a, b])
    assert saved[0]["id"] == worked.iid and saved[0]["position"] == 0
    assert saved[0]["title"] == "Angles, fixed"
    assert saved[0]["settings"] == {"file": fixed, "name": "angles-2.html"}
    assert _count("step_states") == 1 and _count("interactive_events") == 1


def _on_screen(w, **report):
    """Aisha has the interactive on screen and her page reports `report` (time alone by
    default), then the run ends so the lesson can be edited. Returns her id."""
    from app.services import runs, step_states, students

    sid = students.add(w.cid, "Aisha")
    runs.go_to(w.rid, 1)
    args = {"progress": None, "score": None, "completed": False, "events": [], "dropped": 0,
            "seconds": 1}
    args.update(report)
    step_states.report(w.rid, sid, w.iid, **args)
    runs.end(w.rid)
    return sid


@pytest.mark.parametrize("report", [{"seconds": 1}, {"seconds": 30, "dropped": 2}])
def test_a_step_only_viewed_can_be_removed(interactive, report):
    """Time on screen (and events the page sent that were dropped) is no one's work: the
    reporter sends seconds on its own, so one second on screen must not pin the step."""
    w = interactive
    _on_screen(w, **report)
    assert _count("step_states") == 1
    a, _, b = _keep(w)
    saved = lessons.replace_steps(w.tid, w.lid, [a, b])
    assert [s["title"] for s in saved] == ["A", "B"]
    assert _count("step_states") == 0


def test_a_step_only_viewed_can_be_retyped(interactive):
    w = interactive
    _on_screen(w, seconds=45)
    steps = _keep(w)
    steps[1] = {"id": w.iid, "type": "slides", "title": "", "settings": {"first": 1, "last": 1}}
    saved = lessons.replace_steps(w.tid, w.lid, steps)
    assert (saved[1]["id"], saved[1]["type"]) == (w.iid, "slides")
    assert _count("step_states") == 0


def test_removing_a_viewed_step_keeps_other_steps_rows(interactive):
    """Only the removed step's rows go: another interactive's time on screen stays."""
    from app.services import files, runs, step_states

    w = interactive
    other = files.put(b"<p>other</p>", "text/html")
    runs.end(w.rid)
    a, mid, b = _keep(w)
    saved = lessons.replace_steps(w.tid, w.lid, [a, mid, b, _interactive(other, title="Other")])
    second = saved[3]["id"]
    w.rid = runs.start(w.tid, w.lid, w.cid)
    sid = _on_screen(w, seconds=5)
    runs.reopen(w.rid)
    runs.go_to(w.rid, 3)
    step_states.report(w.rid, sid, second, progress=None, score=None, completed=False,
                       events=[], dropped=0, seconds=7)
    runs.end(w.rid)
    lessons.replace_steps(w.tid, w.lid, [a, b, {"id": second, **_interactive(other)}])
    conn = db.connect()
    try:
        rows = conn.execute("SELECT step_id, seconds FROM step_states").fetchall()
    finally:
        conn.close()
    assert [(r["step_id"], r["seconds"]) for r in rows] == [(second, 7)]


def _save(w):
    from app.services import runs, step_states, students

    sid = students.add(w.cid, "Aisha")
    runs.go_to(w.rid, 1)
    step_states.save(w.rid, sid, w.iid, {"answers": []})
    runs.end(w.rid)


WORK = {
    "an event": lambda w: _on_screen(w, events=[("tap", {})]),
    "saved state": _save,
    "progress, even 0": lambda w: _on_screen(w, progress=0.0),
    "a score": lambda w: _on_screen(w, score=(0, 10)),
    "completion": lambda w: _on_screen(w, completed=True),
}


@pytest.mark.parametrize("work", WORK.values(), ids=WORK.keys())
def test_a_step_with_any_work_is_still_refused(interactive, work):
    w = interactive
    work(w)
    before = lessons.steps(w.lid)
    a, _, b = _keep(w)
    with pytest.raises(Blocked, match=WORK_REMOVED):
        lessons.replace_steps(w.tid, w.lid, [a, b])
    steps = _keep(w)
    steps[1] = {"id": w.iid, "type": "slides", "title": "", "settings": {"first": 1, "last": 1}}
    with pytest.raises(Blocked, match=WORK_RETYPED):
        lessons.replace_steps(w.tid, w.lid, steps)
    assert lessons.steps(w.lid) == before
    assert _count("step_states") == 1


def test_steps_without_work_can_still_be_removed(worked):
    _, mid, _ = _keep(worked)
    (only,) = lessons.replace_steps(worked.tid, worked.lid, [mid])
    assert only["id"] == worked.iid


def test_deleting_a_lesson_with_work_still_succeeds(worked):
    assert _count("step_states") == 1 and _count("interactive_events") == 1
    lessons.delete(worked.tid, worked.lid)
    for table in ("lessons", "steps", "runs", "step_states", "interactive_events"):
        assert _count(table) == 0, table
