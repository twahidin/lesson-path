"""Review edits to a handout: slide ticks, a blank's answers and match case, making a blank from
a selection, and turning one back into text."""

import json

import pytest

from app.core.errors import Blocked
from app.services import answers, classes, handouts, lessons, runs, snapshot
from app.services.docx_reader import blank_context
from test_handouts import LIVE, _answer, _doc, _section, ended, lesson  # noqa: F401
from docx_fixtures import hl, sample_handout


@pytest.fixture
def made(ended):
    """The ended world with the sample handout imported."""
    ended.view = handouts.import_docx(ended.tid, ended.lid, sample_handout(), "loops.docx")
    return ended


def _text_run(view, heading, needle):
    """(section, block index, run) of the text run containing `needle`."""
    section = _section(view, heading)
    for i, block in enumerate(section["blocks"]):
        for run in block.get("runs", []):
            if needle in run.get("text", ""):
                return section, i, run
    raise AssertionError(needle)


def _all_runs(block):
    if block["t"] == "table":
        return [r for row in block["rows"] for cell in row for r in cell]
    return block.get("runs", [])


def _ctx(conn, bid):
    r = conn.execute("SELECT before_text, after_text FROM blanks WHERE id = ?", (bid,)).fetchone()
    return r["before_text"], r["after_text"]


# ---- slide ticks

def test_set_slides_saves_sorted_unique_and_bumps_version(made):
    sid = made.view["sections"][1]["id"]
    view = handouts.set_slides(made.tid, made.lid, sid, [3, 1, 3, 2])
    assert _section(view, "Counting loops")["slides"] == [1, 2, 3]
    assert view["version"] == made.view["version"] + 1
    view = handouts.set_slides(made.tid, made.lid, sid, [])
    assert _section(view, "Counting loops")["slides"] == []
    assert view["version"] == made.view["version"] + 2


@pytest.mark.parametrize("bad", [[0], [6], [1, 7], [-1]])
def test_set_slides_outside_the_deck_is_refused(made, bad):
    sid = made.view["sections"][1]["id"]
    with pytest.raises(ValueError, match="Choose slides from 1 to 5"):
        handouts.set_slides(made.tid, made.lid, sid, bad)
    assert handouts.teacher_view(made.lid)["version"] == made.view["version"]


def test_set_slides_needs_a_ready_deck(lesson):
    view = handouts.import_docx(lesson.tid, lesson.lid, sample_handout(), "l.docx")
    with pytest.raises(ValueError, match="Upload the slides first"):
        handouts.set_slides(lesson.tid, lesson.lid, view["sections"][0]["id"], [1])


def test_set_slides_is_refused_during_a_live_run(made):
    runs.reopen(made.rid)
    with pytest.raises(Blocked, match=LIVE):
        handouts.set_slides(made.tid, made.lid, made.view["sections"][0]["id"], [1])


def test_section_of_another_lesson_is_404(made):
    mine = lessons.create(made.tid, "Second")
    other = handouts.import_docx(made.tid, mine, sample_handout(), "l.docx")
    foreign = other["sections"][0]["id"]
    with pytest.raises(LookupError):
        handouts.set_slides(made.tid, made.lid, foreign, [1])
    with pytest.raises(LookupError):
        handouts.make_blank(made.tid, made.lid, foreign, 1, 0, 1)
    with pytest.raises(LookupError):
        handouts.edit_blank(made.tid, made.lid, other["blanks"][0]["id"], answers=["x"], match_case=None)
    with pytest.raises(LookupError):
        handouts.unblank(made.tid, made.lid, other["blanks"][0]["id"])
    # another teacher's lesson
    with pytest.raises(LookupError):
        handouts.set_slides(made.tid + 99, made.lid, made.view["sections"][0]["id"], [1])


# ---- edit_blank

def test_edit_blank_cleans_answers_and_keeps_the_version(made):
    bid = made.view["blanks"][0]["id"]
    view = handouts.edit_blank(
        made.tid, made.lid, bid, answers=["  four ", "", "FOUR", "4", "   "], match_case=None
    )
    assert next(b for b in view["blanks"] if b["id"] == bid)["answers"] == ["four", "4"]
    assert view["version"] == made.view["version"]


def test_edit_blank_match_case_decides_duplicates(made):
    bid = made.view["blanks"][0]["id"]
    view = handouts.edit_blank(made.tid, made.lid, bid, answers=["A", "a"], match_case=True)
    blank = next(b for b in view["blanks"] if b["id"] == bid)
    assert (blank["answers"], blank["match_case"]) == (["A", "a"], True)
    view = handouts.edit_blank(made.tid, made.lid, bid, answers=None, match_case=False)
    blank = next(b for b in view["blanks"] if b["id"] == bid)
    assert (blank["answers"], blank["match_case"]) == (["A", "a"], False)  # only answers change it


def test_edit_blank_limits(made):
    bid = made.view["blanks"][0]["id"]
    with pytest.raises(ValueError):
        handouts.edit_blank(made.tid, made.lid, bid, answers=[str(i) for i in range(11)], match_case=None)
    with pytest.raises(ValueError):
        handouts.edit_blank(made.tid, made.lid, bid, answers=["x" * 201], match_case=None)
    ok = handouts.edit_blank(
        made.tid, made.lid, bid, answers=[str(i) for i in range(10)] + ["3"], match_case=None
    )
    assert len(next(b for b in ok["blanks"] if b["id"] == bid)["answers"]) == 10
    ok = handouts.edit_blank(made.tid, made.lid, bid, answers=["x" * 200], match_case=None)
    assert len(next(b for b in ok["blanks"] if b["id"] == bid)["answers"][0]) == 200
    ok = handouts.edit_blank(made.tid, made.lid, bid, answers=[], match_case=None)
    assert next(b for b in ok["blanks"] if b["id"] == bid)["answers"] == []


def test_answers_can_be_edited_during_a_live_run(made):
    runs.reopen(made.rid)
    bid = made.view["blanks"][0]["id"]
    view = handouts.edit_blank(made.tid, made.lid, bid, answers=["for", "4"], match_case=True)
    blank = next(b for b in view["blanks"] if b["id"] == bid)
    assert (blank["answers"], blank["match_case"]) == (["for", "4"], True)
    assert view["version"] == made.view["version"]


def _rev(run_id):
    return snapshot.run(run_id)["rev"]


def test_a_key_fixed_after_release_bumps_the_version_and_every_live_run(made):
    """A live run has released its answers: a change to a blank's answers or match case moves
    the handout's version, and every live run of the lesson moves its revision with it (each
    snapshot carries the version), so the students' devices fetch the handout again."""
    runs.reopen(made.rid)
    answers.release(made.rid)
    other = runs.start(made.tid, made.lid, classes.create(made.tid, "3B"))  # live, not released
    bid = made.view["blanks"][0]["id"]
    version, revs = made.view["version"], (_rev(made.rid), _rev(other))

    view = handouts.edit_blank(made.tid, made.lid, bid, answers=["zzz"], match_case=None)
    assert view["version"] == version + 1
    assert (_rev(made.rid), _rev(other)) == (revs[0] + 1, revs[1] + 1)
    for rid in (made.rid, other):
        assert snapshot.run(rid)["handout"] == {"version": version + 1}

    view = handouts.edit_blank(made.tid, made.lid, bid, answers=None, match_case=True)
    assert view["version"] == version + 2
    assert (_rev(made.rid), _rev(other)) == (revs[0] + 2, revs[1] + 2)

    # the same answers and match case again change nothing, so nothing moves
    view = handouts.edit_blank(made.tid, made.lid, bid, answers=["zzz", " zzz "], match_case=True)
    assert view["version"] == version + 2
    assert (_rev(made.rid), _rev(other)) == (revs[0] + 2, revs[1] + 2)


def test_a_key_fixed_with_no_released_live_run_keeps_the_version(made):
    """Released, but the run has ended (no one is looking); then live, but not released: the
    version stays, as an edit before release always has."""
    answers.release(made.rid)
    bid = made.view["blanks"][0]["id"]
    rev = _rev(made.rid)
    view = handouts.edit_blank(made.tid, made.lid, bid, answers=["zzz"], match_case=True)
    assert view["version"] == made.view["version"]
    assert _rev(made.rid) == rev
    other = runs.start(made.tid, made.lid, classes.create(made.tid, "3B"))
    rev = _rev(other)
    view = handouts.edit_blank(made.tid, made.lid, bid, answers=["yyy"], match_case=False)
    assert view["version"] == made.view["version"]
    assert _rev(other) == rev


# ---- make_blank

def test_make_blank_splits_the_run(made, conn):
    section, bi, run = _text_run(made.view, "Counting loops", "Each pass")
    text = run["text"]
    start = text.index("loop")
    end = start + len("loop")
    before_blank_count = len(made.view["blanks"])
    view = handouts.make_blank(made.tid, made.lid, section["id"], run["id"], start, end)
    assert view["version"] == made.view["version"] + 1
    assert len(view["blanks"]) == before_blank_count + 1
    new = max(view["blanks"], key=lambda b: b["id"])
    assert (new["answers"], new["code"], new["match_case"], new["answered"]) == (["loop"], False, False, 0)
    runs_ = _all_runs(_section(view, "Counting loops")["blocks"][bi])
    i = runs_.index({"blank": new["id"]})
    assert runs_[i - 1]["id"] == run["id"] and runs_[i - 1]["text"] == text[:start]
    assert runs_[i + 1]["text"] == text[end:]
    assert runs_[i + 1]["id"] == 20  # the sample's next_run_id
    assert conn.execute("SELECT next_run_id FROM handouts").fetchone()[0] == 21
    block = _section(view, "Counting loops")["blocks"][bi]
    assert _ctx(conn, new["id"]) == blank_context(block, new["id"])
    assert "loop" not in json.dumps([r for r in runs_ if "blank" in r])
    # the other blank of that block was reworked too
    other = [r["blank"] for r in runs_ if "blank" in r and r["blank"] != new["id"]][0]
    assert _ctx(conn, other) == blank_context(block, other)
    assert "_" in _ctx(conn, other)[0] + _ctx(conn, other)[1]


def test_make_blank_trims_the_selection(made):
    section, _, run = _text_run(made.view, "Counting loops", "Each pass")
    text = run["text"]
    start = text.index("Each")
    view = handouts.make_blank(made.tid, made.lid, section["id"], run["id"], start, start + 5)
    assert max(view["blanks"], key=lambda b: b["id"])["answers"] == ["Each"]


def test_make_blank_with_nothing_selected(made):
    section, _, run = _text_run(made.view, "Counting loops", "Each pass")
    for s, e in [(0, 0), (4, 4)]:
        with pytest.raises(ValueError, match="Select a word first"):
            handouts.make_blank(made.tid, made.lid, section["id"], run["id"], s, e)
    spaced = run["text"].index(" ")
    with pytest.raises(ValueError, match="Select a word first"):
        handouts.make_blank(made.tid, made.lid, section["id"], run["id"], spaced, spaced + 1)
    with pytest.raises(ValueError):
        handouts.make_blank(made.tid, made.lid, section["id"], run["id"], 0, 10_000)
    assert handouts.teacher_view(made.lid)["version"] == made.view["version"]


def test_make_blank_counts_code_points(lesson):
    doc = _doc(("Maths", [["π = 3.14 here"]]))
    view = handouts.import_docx(lesson.tid, lesson.lid, doc, "m.docx")
    section, _, run = _text_run(view, "Maths", "π")
    assert run["text"] == "π = 3.14 here"
    view = handouts.make_blank(lesson.tid, lesson.lid, section["id"], run["id"], 4, 8)
    assert view["blanks"][0]["answers"] == ["3.14"]
    runs_ = _all_runs(_section(view, "Maths")["blocks"][0])
    assert [r.get("text") for r in runs_ if "text" in r] == ["π = ", " here"]


def test_make_blank_takes_the_runs_code_flag_and_works_in_a_table(made):
    # a code run
    code = made.view["sections"][1]["blocks"][2]
    run = next(r for r in code["runs"] if "text" in r and r.get("code") and r["text"].strip())
    section = made.view["sections"][1]
    view = handouts.make_blank(made.tid, made.lid, section["id"], run["id"], 0, 1)
    assert max(view["blanks"], key=lambda b: b["id"])["code"] is True
    # a table cell
    section = _section(made.view, "Condition loops")
    table = next(b for b in section["blocks"] if b["t"] == "table")
    cell = next(r for r in table["rows"][0][0] if "text" in r)
    view = handouts.make_blank(made.tid, made.lid, section["id"], cell["id"], 0, 4)
    assert max(view["blanks"], key=lambda b: b["id"])["answers"] == [cell["text"][:4].strip()]


def test_make_blank_unknown_run_is_404(made):
    section = made.view["sections"][1]
    with pytest.raises(LookupError):
        handouts.make_blank(made.tid, made.lid, section["id"], 9999, 0, 1)


def test_make_blank_is_refused_during_a_live_run(made):
    section, _, run = _text_run(made.view, "Counting loops", "Each pass")
    runs.reopen(made.rid)
    with pytest.raises(Blocked, match=LIVE):
        handouts.make_blank(made.tid, made.lid, section["id"], run["id"], 0, 4)
    assert handouts.teacher_view(made.lid)["version"] == made.view["version"]


# ---- unblank

def test_unblank_restores_the_first_answer_as_text(made, conn):
    blank = next(b for b in made.view["blanks"] if b["answers"] == ["iteration", "pass"])
    view = handouts.unblank(made.tid, made.lid, blank["id"])
    assert view["version"] == made.view["version"] + 1
    assert blank["id"] not in [b["id"] for b in view["blanks"]]
    assert conn.execute("SELECT 1 FROM blanks WHERE id = ?", (blank["id"],)).fetchone() is None
    section = _section(view, "Counting loops")
    block = section["blocks"][1]
    assert any(r.get("text") == "iteration" and r["id"] == 20 for r in block["runs"])
    assert conn.execute("SELECT next_run_id FROM handouts").fetchone()[0] == 21
    assert [b["number"] for b in view["blanks"]] == [1, 2, 3, 4, 5]


def test_unblank_with_no_answers_restores_underscores_and_the_code_flag(made):
    code = next(b for b in made.view["blanks"] if b["code"])
    handouts.edit_blank(made.tid, made.lid, code["id"], answers=[], match_case=None)
    view = handouts.unblank(made.tid, made.lid, code["id"])
    runs_ = _all_runs(_section(view, "Counting loops")["blocks"][2])
    run = next(r for r in runs_ if r.get("text") == "_____")
    assert run.get("code") is True


def test_unblank_reworks_the_blocks_other_blanks_context(made, conn):
    a = next(b for b in made.view["blanks"] if b["answers"] == ["iteration", "pass"])
    handouts.unblank(made.tid, made.lid, a["id"])
    view = handouts.teacher_view(made.lid)
    for b in view["blanks"]:
        for s in view["sections"]:
            for block in s["blocks"]:
                if {"blank": b["id"]} in _all_runs(block):
                    assert _ctx(conn, b["id"]) == blank_context(block, b["id"])


def test_unblank_is_refused_once_a_student_answered(made):
    bid = made.view["blanks"][0]["id"]
    _answer(made.rid, made.sid, bid, "for")
    with pytest.raises(Blocked, match="Students have answered this blank in an earlier lesson"):
        handouts.unblank(made.tid, made.lid, bid)
    assert handouts.teacher_view(made.lid)["version"] == made.view["version"]


def test_unblank_ignores_empty_answers(made, conn):
    bid = made.view["blanks"][0]["id"]
    _answer(made.rid, made.sid, bid, "")
    view = handouts.unblank(made.tid, made.lid, bid)
    assert bid not in [b["id"] for b in view["blanks"]]
    assert conn.execute("SELECT COUNT(*) FROM blank_answers").fetchone()[0] == 0


def test_unblank_is_refused_during_a_live_run(made):
    runs.reopen(made.rid)
    with pytest.raises(Blocked, match=LIVE):
        handouts.unblank(made.tid, made.lid, made.view["blanks"][0]["id"])


def test_make_then_unblank_round_trips_the_text(lesson):
    doc = _doc(("Loops", [["A for loop."]]))
    view = handouts.import_docx(lesson.tid, lesson.lid, doc, "l.docx")
    section, _, run = _text_run(view, "Loops", "for")
    view = handouts.make_blank(lesson.tid, lesson.lid, section["id"], run["id"], 2, 5)
    view = handouts.unblank(lesson.tid, lesson.lid, view["blanks"][0]["id"])
    text = "".join(r["text"] for r in _section(view, "Loops")["blocks"][0]["runs"])
    assert text == "A for loop."
