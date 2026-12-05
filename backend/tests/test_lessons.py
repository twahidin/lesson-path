import pytest

from app import db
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
