"""Checking a student's answer: how two answers are compared. Saving a student's answers,
releasing the right ones, and what the student is shown before and after."""

import pytest

from app import db
from app.core.errors import Blocked
from app.services import answers, handouts, lessons, members, runs, snapshot, students
from app.services.answers import normalise
from docx_fixtures import two_blanks

TAB_A = "tab-aaaaaaaa"
TAB_B = "tab-bbbbbbbb"


@pytest.mark.parametrize(
    ("value", "match_case", "expected"),
    [
        ("  Print(“hi”) ", False, 'print("hi")'),
        ("  Print(“hi”) ", True, 'Print("hi")'),
        ("a   b", False, "a b"),
        ("it’s ‘x’ ‚y‛ 5′", False, "it's 'x' 'y' 5'"),
        ("„a‟ 6″", False, '"a" 6"'),
        ("a\u00a0b\u2009c\u3000d\t\ne", False, "a b c d e"),  # no-break, thin, ideographic
        ("Cafe\u0301", True, "Caf\u00e9"),  # NFC: e + combining acute is \u00e9
        ("STRASSE", False, "strasse"),
        ("Straße", False, "strasse"),  # casefold, not lower
    ],
)
def test_normalise(value, match_case, expected):
    assert normalise(value, match_case) == expected


@pytest.mark.parametrize(
    ("value", "accepted", "match_case", "expected"),
    [
        ("  Print(“hi”) ", ['print("hi")'], False, True),  # an iPad's capitals and curly quotes
        ("  Print(“hi”) ", ['print("hi")'], True, False),
        ('print("hi")', ['print("hi")'], True, True),
        ("  WHILE ", ["for", "while"], False, True),  # any accepted answer will do
        ("whilst", ["while"], False, False),
        ("for\u00a0loop", ["for loop"], False, True),  # a no-break space counts as a space
        ("for loop", ["for\u2009\u00a0loop"], False, True),
        ("", ["for"], False, False),
        ("   ", ["", " "], False, False),  # empty is never right, even against an empty answer
        ("for", [], False, False),  # no accepted answers: nothing is right
    ],
)
def test_is_correct(value, accepted, match_case, expected):
    assert answers.is_correct(value, accepted, match_case) is expected


# ---------------------------------------------------------------------------------------------
# Saving


@pytest.fixture
def live(with_handout):
    """A live run of a lesson whose handout has two blanks ("for", "while"), and a student."""
    w = with_handout()
    w.sid = students.add(w.cid, "Aisha")
    w.b1, w.b2 = [b["id"] for b in w.handout["blanks"]]
    return w


def _stored(run_id, student_id, blank_id):
    c = db.connect()
    try:
        return c.execute(
            "SELECT value, client, seq, updated_at FROM blank_answers"
            " WHERE run_id = ? AND student_id = ? AND blank_id = ?",
            (run_id, student_id, blank_id),
        ).fetchone()
    finally:
        c.close()


def _count_answers():
    c = db.connect()
    try:
        return c.execute("SELECT COUNT(*) FROM blank_answers").fetchone()[0]
    finally:
        c.close()


def _member(run_id, student_id):
    c = db.connect()
    try:
        return c.execute(
            "SELECT * FROM run_members WHERE run_id = ? AND student_id = ?", (run_id, student_id)
        ).fetchone()
    finally:
        c.close()


def _run_rev(run_id):
    c = db.connect()
    try:
        return c.execute("SELECT rev FROM runs WHERE id = ?", (run_id,)).fetchone()["rev"]
    finally:
        c.close()


def test_save_stores_each_answer(live):
    out = answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1), (live.b2, "until", 2)])
    assert out == {"saved": [live.b1, live.b2], "ignored": []}
    first, second = _stored(live.rid, live.sid, live.b1), _stored(live.rid, live.sid, live.b2)
    assert (first["value"], first["client"], first["seq"]) == ("for", TAB_A, 1)
    assert (second["value"], second["client"], second["seq"]) == ("until", TAB_A, 2)


def test_save_keeps_the_newest_by_seq(live):
    assert answers.save(live.rid, live.sid, TAB_A, [(live.b1, "five", 5)]) == {
        "saved": [live.b1], "ignored": [],
    }
    assert answers.save(live.rid, live.sid, TAB_A, [(live.b1, "three", 3)]) == {
        "saved": [], "ignored": [live.b1],
    }
    assert _stored(live.rid, live.sid, live.b1)["value"] == "five"
    assert _stored(live.rid, live.sid, live.b1)["seq"] == 5


def test_the_same_seq_from_the_same_tab_is_ignored(live):
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "first", 5)])
    out = answers.save(live.rid, live.sid, TAB_A, [(live.b1, "again", 5), (live.b2, "x", 6)])
    assert out == {"saved": [live.b2], "ignored": [live.b1]}
    assert _stored(live.rid, live.sid, live.b1)["value"] == "first"


def test_a_second_device_with_a_lower_seq_still_saves(live):
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "nine", 9)])
    out = answers.save(live.rid, live.sid, TAB_B, [(live.b1, "one", 1)])
    assert out == {"saved": [live.b1], "ignored": []}
    row = _stored(live.rid, live.sid, live.b1)
    assert (row["value"], row["client"], row["seq"]) == ("one", TAB_B, 1)
    # the last to arrive wins across tabs: tab A's late seq 8 is not compared with B's seq 1
    assert answers.save(live.rid, live.sid, TAB_A, [(live.b1, "eight", 8)])["saved"] == [live.b1]
    assert _stored(live.rid, live.sid, live.b1)["value"] == "eight"


def test_one_students_answers_never_touch_anothers(live):
    other = students.add(live.cid, "Ben")
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "mine", 9)])
    assert answers.save(live.rid, other, TAB_A, [(live.b1, "yours", 1)])["saved"] == [live.b1]
    assert _stored(live.rid, live.sid, live.b1)["value"] == "mine"
    assert _stored(live.rid, other, live.b1)["value"] == "yours"


def test_save_stores_a_blank_answer_as_empty_and_any_other_as_typed(live):
    blank, typed = " \u00a0\u2009\t ", "  Print(“hi”) "  # only spaces: no-break, thin, tab
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, blank, 1), (live.b2, typed, 2)])
    assert _stored(live.rid, live.sid, live.b1)["value"] == ""
    assert _stored(live.rid, live.sid, live.b2)["value"] == "  Print(“hi”) "


def test_save_takes_200_characters_and_refuses_201(live):
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "x" * 200, 1)])
    assert _stored(live.rid, live.sid, live.b1)["value"] == "x" * 200
    with pytest.raises(ValueError, match="200 characters"):
        answers.save(live.rid, live.sid, TAB_A, [(live.b2, "ok", 2), (live.b1, "y" * 201, 3)])
    assert _stored(live.rid, live.sid, live.b2) is None  # nothing of a refused save is written
    assert _stored(live.rid, live.sid, live.b1)["value"] == "x" * 200


def test_save_refuses_a_blank_not_in_the_lessons_handout(live):
    other = lessons.create(live.tid, "Other")
    foreign = handouts.import_docx(live.tid, other, two_blanks("if", "else"), "o.docx")
    fid = foreign["blanks"][0]["id"]
    for bad in (fid, 99999):
        with pytest.raises(ValueError, match="isn't in this lesson's handout"):
            answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1), (bad, "x", 2)])
    assert _count_answers() == 0


def test_save_refuses_the_same_blank_twice_in_one_request(live):
    with pytest.raises(ValueError, match="once"):
        answers.save(live.rid, live.sid, TAB_A, [(live.b1, "a", 1), (live.b1, "b", 2)])
    assert _count_answers() == 0


def test_save_of_nothing_writes_nothing(live):
    assert answers.save(live.rid, live.sid, TAB_A, []) == {"saved": [], "ignored": []}
    assert _member(live.rid, live.sid) is None


def test_save_does_not_bump_revisions(live):
    members.touch(live.rid, live.sid)
    run_rev, me_rev = _run_rev(live.rid), _member(live.rid, live.sid)["rev"]
    cached = snapshot.run(live.rid)
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1)])
    answers.save(live.rid, live.sid, TAB_B, [(live.b1, "four", 1), (live.b2, "while", 2)])
    assert _run_rev(live.rid) == run_rev
    assert _member(live.rid, live.sid)["rev"] == me_rev
    assert snapshot.run(live.rid) is cached


def test_save_joins_the_student_and_records_activity(live, clock):
    stamp = clock(0)
    assert _member(live.rid, live.sid) is None
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1)])
    row = _member(live.rid, live.sid)
    assert row is not None and row["last_activity_at"] == stamp and row["rev"] == 0
    later = clock(30)
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "fore", 0)])  # ignored, but still typing
    assert _member(live.rid, live.sid)["last_activity_at"] == later


def test_save_after_release_is_kept_for_ten_seconds(live, clock):
    clock(0)
    answers.release(live.rid)
    for t in (9, 10):
        clock(t)
        assert answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", t)])["saved"] == [live.b1]
    clock(11)
    with pytest.raises(Blocked, match="^Your teacher has released the answers$"):
        answers.save(live.rid, live.sid, TAB_A, [(live.b1, "late", 11)])
    assert answers.RELEASED == "Your teacher has released the answers"
    assert _stored(live.rid, live.sid, live.b1)["value"] == "for"


def test_save_after_the_run_ends_is_kept_for_ten_seconds(live, clock):
    clock(0)
    runs.end(live.rid)
    for t in (9, 10):
        clock(t)
        assert answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", t)])["saved"] == [live.b1]
    clock(11)
    with pytest.raises(Blocked, match=f"^{runs.ENDED}$"):
        answers.save(live.rid, live.sid, TAB_A, [(live.b1, "late", 11)])
    assert _stored(live.rid, live.sid, live.b1)["value"] == "for"


def test_releasing_a_long_ended_run_opens_no_window(live, clock):
    clock(0)
    runs.end(live.rid)
    clock(60)
    answers.release(live.rid)
    clock(61)
    with pytest.raises(Blocked, match=f"^{runs.ENDED}$"):
        answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1)])


def test_a_reopened_run_takes_answers_again(live, clock):
    clock(0)
    runs.end(live.rid)
    clock(60)
    runs.reopen(live.rid)
    assert answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1)])["saved"] == [live.b1]


# ---------------------------------------------------------------------------------------------
# Releasing


def _released_at(run_id):
    c = db.connect()
    try:
        return c.execute(
            "SELECT answers_released_at FROM runs WHERE id = ?", (run_id,)
        ).fetchone()[0]
    finally:
        c.close()


def test_release_bumps_the_rev_once(live, clock):
    before = _run_rev(live.rid)
    first = clock(0)
    answers.release(live.rid)
    assert _released_at(live.rid) == first and _run_rev(live.rid) == before + 1
    clock(5)
    answers.release(live.rid)  # a second press does nothing
    assert _released_at(live.rid) == first and _run_rev(live.rid) == before + 1


def test_release_works_on_an_ended_run(live, clock):
    runs.end(live.rid)
    before = _run_rev(live.rid)
    stamp = clock(0)
    answers.release(live.rid)
    assert _released_at(live.rid) == stamp and _run_rev(live.rid) == before + 1


def test_release_of_a_missing_run_is_a_lookup_error(live):
    with pytest.raises(LookupError):
        answers.release(99999)


# ---------------------------------------------------------------------------------------------
# What the student sees


def test_student_view_before_release_carries_no_answers(live):
    other = students.add(live.cid, "Ben")
    answers.save(live.rid, live.sid, TAB_A, [(live.b2, "until", 1)])
    answers.save(live.rid, other, TAB_A, [(live.b1, "Ben's", 1)])
    view = answers.student_view(live.rid, live.sid)
    assert set(view) == {"version", "sections", "blanks", "answers", "released"}
    assert view["version"] == live.handout["version"] and view["released"] is False
    assert view["blanks"] == [{"id": live.b1, "code": False}, {"id": live.b2, "code": False}]
    assert view["answers"] == {str(live.b2): "until"}  # only their own
    teacher = live.handout["sections"]
    assert [set(s) for s in view["sections"]] == [{"id", "heading", "slides", "blocks"}] * 2
    assert [(s["id"], s["heading"], s["slides"], s["blocks"]) for s in view["sections"]] == [
        (s["id"], s["heading"], s["slides"], s["blocks"]) for s in teacher
    ]
    assert "for" not in str(view["sections"]) and "while" not in str(view["sections"])
    assert "results" not in view


def test_student_view_after_release_marks_every_blank(live):
    handouts.edit_blank(live.tid, live.lid, live.b1, answers=["for", "for loop"], match_case=None)
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "  For ", 1)])  # b2 left empty
    answers.release(live.rid)
    view = answers.student_view(live.rid, live.sid)
    assert view["released"] is True
    assert view["answers"] == {str(live.b1): "  For "}
    assert view["results"] == {
        str(live.b1): {"correct": True, "accepted": ["for", "for loop"]},
        str(live.b2): {"correct": False, "accepted": ["while"]},
    }


def test_student_view_of_another_runs_answers_shows_none(live):
    answers.save(live.rid, live.sid, TAB_A, [(live.b1, "for", 1)])
    runs.end(live.rid)
    second = runs.start(live.tid, live.lid, live.cid)
    assert answers.student_view(second, live.sid)["answers"] == {}


def test_student_view_without_a_handout_is_a_lookup_error(world):
    sid = students.add(world.cid, "Aisha")
    with pytest.raises(LookupError):
        answers.student_view(world.rid, sid)


# ---------------------------------------------------------------------------------------------
# The teacher's view of a run's notes


def test_teacher_detail_has_no_answers_yet(live):
    d = answers.teacher_detail(live.rid)
    assert d["released"] is False
    assert [(b["number"], b["answers"], b["filled"], b["correct"], b["right_pct"], b["top_wrong"])
            for b in d["blanks"]] == [(1, ["for"], 0, 0, 0, None), (2, ["while"], 0, 0, 0, None)]
    assert [b["section"] for b in d["blanks"]] == ["Counting loops", "Condition loops"]
    assert [b["id"] for b in d["blanks"]] == [live.b1, live.b2]


def test_teacher_detail_names_the_commonest_wrong_answer_and_its_writers(live):
    ana, ben = live.sid, students.add(live.cid, "Ben")
    cy, di = students.add(live.cid, "Cy"), students.add(live.cid, "Di")
    for sid, value in [(ben, "While "), (ana, "WHILE"), (cy, "while"), (di, "for")]:
        answers.save(live.rid, sid, TAB_A, [(live.b2, value, 1)])
    answers.save(live.rid, ana, TAB_A, [(live.b1, "for", 1)])
    d = answers.teacher_detail(live.rid)
    b1, b2 = d["blanks"]
    assert (b1["filled"], b1["correct"], b1["right_pct"], b1["top_wrong"]) == (1, 1, 100, None)
    assert (b2["filled"], b2["correct"], b2["right_pct"]) == (4, 3, 75)
    assert b2["top_wrong"] == {"value": "for", "names": ["Di"]}


def test_teacher_detail_top_wrong_groups_by_the_normalised_value(live):
    ana, ben = live.sid, students.add(live.cid, "Ben")
    cy, di = students.add(live.cid, "Cy"), students.add(live.cid, "Di")
    for n, (sid, value) in enumerate([(cy, "Whilst"), (ana, "whilst"), (ben, "WHILST"), (di, "do")]):
        db.set_clock(lambda n=n: f"2026-12-06T09:00:0{n}Z")
        answers.save(live.rid, sid, TAB_A, [(live.b2, value, 1)])
    top = answers.teacher_detail(live.rid)["blanks"][1]["top_wrong"]
    # Cy wrote it first, so its raw form is shown; the writers are sorted
    assert top == {"value": "Whilst", "names": ["Aisha", "Ben", "Cy"]}


def test_teacher_detail_ties_break_alphabetically(live):
    ben = students.add(live.cid, "Ben")
    answers.save(live.rid, live.sid, TAB_A, [(live.b2, "zed", 1)])
    answers.save(live.rid, ben, TAB_A, [(live.b2, "alpha", 1)])
    top = answers.teacher_detail(live.rid)["blanks"][1]["top_wrong"]
    assert top == {"value": "alpha", "names": ["Ben"]}


def test_teacher_detail_released_flag(live):
    answers.release(live.rid)
    assert answers.teacher_detail(live.rid)["released"] is True


def test_teacher_detail_without_a_handout_is_a_lookup_error(world):
    with pytest.raises(LookupError):
        answers.teacher_detail(world.rid)
