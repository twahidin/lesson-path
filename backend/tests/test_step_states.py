"""An interactive step's per-student state: reports (progress, score, completion, events, time
on screen), saved state, and their limits."""

import json

import pytest

from app import db
from app.core.errors import Blocked
from app.services import lessons, members, runs, snapshot, step_states, students

NOT_OPEN = "That step isn't open right now"


@pytest.fixture
def iw(interactive):
    """The interactive world with Aisha in the class, and the class on the interactive."""
    w = interactive
    w.sid = students.add(w.cid, "Aisha")
    runs.go_to(w.rid, 1)
    return w


@pytest.fixture
def tick(monkeypatch):
    """`tick(t)` pins the event limiter's clock at `t` seconds."""

    def pin(t: float) -> None:
        monkeypatch.setattr(step_states, "_clock", lambda: t)

    pin(1000.0)
    return pin


def _report(w, sid=None, **kw):
    args = {"progress": None, "score": None, "completed": False, "events": [], "dropped": 0,
            "seconds": 0}
    args.update(kw)
    step_states.report(w.rid, w.sid if sid is None else sid, w.iid, **args)


def _row(w, sid=None):
    c = db.connect()
    try:
        row = c.execute(
            "SELECT * FROM step_states WHERE run_id = ? AND student_id = ? AND step_id = ?",
            (w.rid, w.sid if sid is None else sid, w.iid),
        ).fetchone()
    finally:
        c.close()
    return None if row is None else dict(row)


def _events(w, sid=None):
    c = db.connect()
    try:
        rows = c.execute(
            "SELECT name, data_json, at FROM interactive_events"
            " WHERE run_id = ? AND student_id = ? AND step_id = ? ORDER BY id",
            (w.rid, w.sid if sid is None else sid, w.iid),
        ).fetchall()
    finally:
        c.close()
    return [(r["name"], json.loads(r["data_json"]), r["at"]) for r in rows]


def _member(w):
    c = db.connect()
    try:
        row = c.execute(
            "SELECT rev, last_activity_at FROM run_members WHERE run_id = ? AND student_id = ?",
            (w.rid, w.sid),
        ).fetchone()
    finally:
        c.close()
    return None if row is None else dict(row)


# --- reports ------------------------------------------------------------------------------------


def test_progress_is_last_wins(iw):
    _report(iw, progress=0.3)
    assert _row(iw)["progress"] == 0.3
    _report(iw, progress=0.7)
    assert _row(iw)["progress"] == 0.7
    _report(iw, progress=0.2)
    assert _row(iw)["progress"] == 0.2
    _report(iw, events=[("tap", {})])  # a report without progress keeps it
    assert _row(iw)["progress"] == 0.2


def test_score_is_last_wins(iw):
    _report(iw, score=(3, 10))
    assert (_row(iw)["score"], _row(iw)["max_score"]) == (3, 10)
    _report(iw, score=(7.5, 12))
    assert (_row(iw)["score"], _row(iw)["max_score"]) == (7.5, 12)
    _report(iw, progress=0.5)
    assert (_row(iw)["score"], _row(iw)["max_score"]) == (7.5, 12)


def test_completed_sets_progress_to_1_and_its_time_once(iw, clock):
    first = clock(0)
    _report(iw, progress=0.4, completed=True)
    row = _row(iw)
    assert (row["progress"], row["completed_at"]) == (1.0, first)
    clock(5)
    _report(iw, completed=True)
    assert _row(iw)["completed_at"] == first


def test_a_report_without_completed_never_clears_it(iw, clock):
    first = clock(0)
    _report(iw, completed=True)
    clock(3)
    _report(iw, progress=0.5)
    assert _row(iw)["completed_at"] == first


def test_events_are_stored_and_counted(iw, clock, tick):
    at = clock(0)
    _report(iw, events=[("set_angle", {"deg": 30}), ("check", [1, "two", None])])
    assert _events(iw) == [("set_angle", {"deg": 30}, at), ("check", [1, "two", None], at)]
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (2, 0)
    _report(iw, events=[("set_angle", {"deg": 45})])
    assert _row(iw)["events"] == 3 and len(_events(iw)) == 3


def test_an_11th_event_inside_one_second_is_dropped(iw, tick):
    tick(1000.0)
    _report(iw, events=[("e", i) for i in range(11)])
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (10, 1)
    assert [d for _, d, _ in _events(iw)] == list(range(10))
    tick(1000.5)
    _report(iw, events=[("late", 0)])  # the second is still full
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (10, 2)
    tick(1001.0)
    _report(iw, events=[("next", 0)])  # a second on, the window has rolled past them
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (11, 2)


def test_the_limit_rolls_over_one_second(iw, tick):
    tick(1000.0)
    _report(iw, events=[("a", i) for i in range(6)])
    tick(1000.6)
    _report(iw, events=[("b", i) for i in range(6)])  # 4 fit beside the first 6
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (10, 2)
    tick(1001.2)  # the first 6 have left the window; the 4 from 1000.6 have not
    _report(iw, events=[("c", i) for i in range(10)])
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (16, 6)


def test_the_limit_is_per_student(iw, tick):
    ben = students.add(iw.cid, "Ben")
    _report(iw, events=[("a", i) for i in range(10)])
    _report(iw, sid=ben, events=[("a", i) for i in range(10)])
    assert (_row(iw, ben)["events"], _row(iw, ben)["dropped_events"]) == (10, 0)


def test_the_clients_own_dropped_count_is_added(iw, tick):
    _report(iw, events=[("a", i) for i in range(12)], dropped=5)
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (10, 7)
    _report(iw, dropped=3)
    assert _row(iw)["dropped_events"] == 10


def test_a_bad_event_is_dropped_and_counted(iw, tick):
    _report(iw, events=[
        ("n" * 65, 1),            # name too long
        ("", 1),                  # name empty
        (5, 1),                   # name not text
        ("x", "d" * 3000),        # 3 KB of data
        ("x", float("nan")),      # not JSON
        ("x", {1, 2}),            # not JSON either
        ("\ud800", 1),            # a lone surrogate cannot be stored as UTF-8
        ("x", "\udfff"),
    ])
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (0, 8)
    assert _events(iw) == []


def test_event_limits_are_inclusive_and_counted_in_utf8_bytes(iw, tick):
    _report(iw, events=[
        ("n" * 64, "d" * 2046),   # '"' + 2046 + '"' is 2048 bytes
        ("é", "é" * 1023),        # 2046 bytes of é and two quotes
        ("x", "d" * 2047),        # 2049 bytes
        ("x", "é" * 1024),        # 1026 characters, but 2050 bytes
    ])
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (2, 2)
    assert [n for n, _, _ in _events(iw)] == ["n" * 64, "é"]


def test_bad_events_use_none_of_the_limit(iw, tick):
    _report(iw, events=[("", 1)] * 10 + [("ok", i) for i in range(10)])
    assert (_row(iw)["events"], _row(iw)["dropped_events"]) == (10, 10)


def test_seconds_add_up(iw):
    _report(iw, seconds=30)
    _report(iw, seconds=30)
    _report(iw, seconds=0, progress=0.1)
    assert _row(iw)["seconds"] == 60


@pytest.mark.parametrize("bad", [-1, 121, 500])
def test_seconds_are_0_to_120_per_report(iw, bad):
    with pytest.raises(ValueError, match="120"):
        _report(iw, seconds=bad)
    assert _row(iw) is None
    _report(iw, seconds=120)
    assert _row(iw)["seconds"] == 120


@pytest.mark.parametrize("kw", [
    {"progress": -0.1}, {"progress": 1.5}, {"progress": float("nan")},
    {"score": (1, 0)}, {"score": (-1, 10)}, {"score": (11, 10)}, {"score": (1, float("inf"))},
    {"dropped": -1},
])
def test_bad_figures_are_refused(iw, kw):
    with pytest.raises(ValueError):
        _report(iw, **kw)
    assert _row(iw) is None


def test_a_report_moves_no_revision_and_records_activity(iw, clock):
    at = clock(0)
    members.touch(iw.rid, iw.sid)
    rev = snapshot.run(iw.rid)["rev"]
    before = _member(iw)
    assert before["last_activity_at"] is None
    _report(iw, progress=0.5)
    assert snapshot.run(iw.rid)["rev"] == rev
    assert _member(iw) == {"rev": before["rev"], "last_activity_at": at}


def test_a_report_of_only_seconds_is_not_activity(iw, clock):
    clock(0)
    members.touch(iw.rid, iw.sid)
    clock(10)
    _report(iw, seconds=30)
    assert _row(iw)["seconds"] == 30
    assert _member(iw)["last_activity_at"] is None
    at = clock(20)
    _report(iw, dropped=1)  # the page did something, even if all of it was dropped
    assert _member(iw)["last_activity_at"] == at
    clock(30)
    _report(iw, seconds=30)
    assert _member(iw)["last_activity_at"] == at


def test_a_report_joins_a_student_who_has_not_polled(iw):
    assert _member(iw) is None
    _report(iw, progress=0.5)
    assert _member(iw) is not None


# --- gates --------------------------------------------------------------------------------------


def test_a_locked_step_is_refused(iw):
    runs.go_to(iw.rid, 0)  # the class went back: the interactive is ahead of it
    with pytest.raises(Blocked, match=NOT_OPEN):
        _report(iw, progress=0.5)
    with pytest.raises(Blocked, match=NOT_OPEN):
        step_states.save(iw.rid, iw.sid, iw.iid, {"a": 1})
    with pytest.raises(Blocked, match=NOT_OPEN):
        step_states.load(iw.rid, iw.sid, iw.iid)
    assert _row(iw) is None


def test_a_step_of_another_lesson_is_refused(iw):
    other = lessons.create(iw.tid, "Other")
    with db.transaction() as conn:
        foreign = conn.execute(
            "INSERT INTO steps (lesson_id, position, type, title, settings_json, created_at)"
            " VALUES (?, 0, 'slides', 'X', '{}', ?)", (other, db.now())).lastrowid
    for step_id in (99999, foreign):
        with pytest.raises(ValueError, match="isn't in this lesson"):
            step_states.report(iw.rid, iw.sid, step_id, progress=0.5, score=None,
                               completed=False, events=[], dropped=0, seconds=0)
        with pytest.raises(ValueError, match="isn't in this lesson"):
            step_states.save(iw.rid, iw.sid, step_id, {})
        with pytest.raises(ValueError, match="isn't in this lesson"):
            step_states.load(iw.rid, iw.sid, step_id)


def test_only_an_interactive_step_takes_writes(iw):
    slides = iw.steps[2]
    runs.go_to(iw.rid, 2)  # open
    with pytest.raises(ValueError, match="That step doesn't take reports"):
        step_states.report(iw.rid, iw.sid, slides, progress=0.5, score=None, completed=False,
                           events=[("tap", 1)], dropped=0, seconds=5)
    with pytest.raises(ValueError, match="That step doesn't take reports"):
        step_states.save(iw.rid, iw.sid, slides, {"a": 1})
    with pytest.raises(ValueError, match="That step doesn't take reports"):
        step_states.load(iw.rid, iw.sid, slides)
    assert _member(iw) is None  # not even joined


def test_the_step_just_left_still_takes_writes(iw):
    runs.move(iw.rid, "next", expected=(1, 0))  # on to slides B: the interactive is in review
    _report(iw, progress=0.9, completed=True)
    step_states.save(iw.rid, iw.sid, iw.iid, {"answers": [1, 2]})
    assert _row(iw)["progress"] == 1.0
    assert step_states.load(iw.rid, iw.sid, iw.iid) == {"answers": [1, 2]}


def test_an_ended_run_takes_writes_for_10_seconds(iw, clock):
    clock(0)
    runs.end(iw.rid)
    clock(10)
    step_states.save(iw.rid, iw.sid, iw.iid, {"v": 10})
    _report(iw, progress=0.5)
    assert step_states.load(iw.rid, iw.sid, iw.iid) == {"v": 10}
    clock(11)
    with pytest.raises(Blocked, match="This lesson has ended"):
        step_states.save(iw.rid, iw.sid, iw.iid, {"v": 11})
    with pytest.raises(Blocked, match="This lesson has ended"):
        _report(iw, progress=0.9)
    assert _row(iw)["progress"] == 0.5


# --- saved state --------------------------------------------------------------------------------


def test_load_before_any_save_is_none(iw):
    assert step_states.load(iw.rid, iw.sid, iw.iid) is None
    _report(iw, progress=0.5)  # a report is not saved state
    assert step_states.load(iw.rid, iw.sid, iw.iid) is None


def test_save_and_load_round_trip_per_student(iw):
    ben = students.add(iw.cid, "Ben")
    state = {"answers": ["é", 2, None, True], "n": 1.5}
    step_states.save(iw.rid, iw.sid, iw.iid, state)
    assert step_states.load(iw.rid, iw.sid, iw.iid) == state
    assert step_states.load(iw.rid, ben, iw.iid) is None
    step_states.save(iw.rid, iw.sid, iw.iid, [1])
    assert step_states.load(iw.rid, iw.sid, iw.iid) == [1]


def test_save_takes_at_most_64_kb_of_json(iw):
    at_limit = "x" * (64 * 1024 - 2)  # the two quotes make it 65536 bytes
    step_states.save(iw.rid, iw.sid, iw.iid, at_limit)
    with pytest.raises(ValueError, match="Saved state is over 64 KB"):
        step_states.save(iw.rid, iw.sid, iw.iid, at_limit + "x")
    with pytest.raises(ValueError, match="Saved state is over 64 KB"):
        step_states.save(iw.rid, iw.sid, iw.iid, "é" * (32 * 1024))  # 32 K characters, 64 KB + 2
    assert step_states.load(iw.rid, iw.sid, iw.iid) == at_limit


@pytest.mark.parametrize("bad", [float("nan"), {1, 2}, "\ud800"])
def test_save_refuses_what_is_not_json(iw, bad):
    with pytest.raises(ValueError):
        step_states.save(iw.rid, iw.sid, iw.iid, bad)
    assert _row(iw) is None


def test_save_moves_no_revision_and_records_activity(iw, clock):
    at = clock(0)
    members.touch(iw.rid, iw.sid)
    rev = snapshot.run(iw.rid)["rev"]
    member_rev = _member(iw)["rev"]
    step_states.save(iw.rid, iw.sid, iw.iid, {"a": 1})
    assert snapshot.run(iw.rid)["rev"] == rev
    assert _member(iw) == {"rev": member_rev, "last_activity_at": at}


def test_load_writes_nothing(iw, clock):
    clock(0)
    assert step_states.load(iw.rid, iw.sid, iw.iid) is None
    assert _member(iw) is None and _row(iw) is None
