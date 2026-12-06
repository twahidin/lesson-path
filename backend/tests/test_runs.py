import sqlite3

import pytest

from app import db
from app.core import errors
from app.services import classes, decks, lessons, runs, teachers
from fixtures import make_pptx


def row(rid):
    c = db.connect()
    try:
        return c.execute("SELECT * FROM runs WHERE id = ?", (rid,)).fetchone()
    finally:
        c.close()


def pos(rid):
    r = row(rid)
    return (r["current_step"], r["current_slide"])


@pytest.fixture
def run_id(world):
    return world.rid


def test_start_lands_on_the_first_slide(world):
    r = row(world.rid)
    assert (r["status"], r["current_step"], r["current_slide"], r["rev"]) == ("live", 0, 0, 0)
    assert r["stretch_first"] is None and r["timer_ends_at"] is None and r["ended_at"] is None
    assert runs.live_for_class(world.cid)["id"] == world.rid
    assert runs.get_owned(world.tid, world.rid)["id"] == world.rid


def test_start_on_a_later_first_slide(world):
    runs.end(world.rid)
    lessons.replace_steps(world.tid, world.lid, [
        {"type": "slides", "title": "", "settings": {"first": 4, "last": 5}}])
    rid = runs.start(world.tid, world.lid, world.cid)
    assert pos(rid) == (0, 3)


def test_next_walks_slides_then_steps(run_id):
    seen = []
    for _ in range(4):
        r = row(run_id)
        seen.append((r["current_step"], r["current_slide"]))
        runs.move(run_id, "next", expected=(r["current_step"], r["current_slide"]))
    assert seen == [(0, 0), (0, 1), (0, 2), (1, 3)]
    with pytest.raises(errors.Blocked, match="last step"):
        runs.move(run_id, "next", expected=(1, 4))


def test_back_walks_back_and_stops_at_the_start(run_id):
    runs.go_to(run_id, 0, 1)
    runs.move(run_id, "back", expected=(0, 1))
    assert pos(run_id) == (0, 0)
    with pytest.raises(errors.Blocked, match="first step"):
        runs.move(run_id, "back", expected=(0, 0))


def test_back_from_a_step_lands_on_previous_range_end(run_id):
    runs.go_to(run_id, 1, None)
    runs.move(run_id, "back", expected=(1, 3))
    assert pos(run_id) == (0, 2)


def test_stale_double_press_is_refused(run_id):
    runs.move(run_id, "next", expected=(0, 0))
    with pytest.raises(errors.Blocked, match="already moved on"):
        runs.move(run_id, "next", expected=(0, 0))
    assert pos(run_id) == (0, 1)


def test_move_on_an_ended_run_is_refused(run_id):
    runs.end(run_id)
    with pytest.raises(errors.Blocked, match="ended"):
        runs.move(run_id, "next", expected=(0, 0))


def test_go_to(world):
    rid = world.rid
    runs.go_to(rid, 1, None)
    assert pos(rid) == (1, 3)
    runs.go_to(rid, 1, 4)
    assert pos(rid) == (1, 4)
    runs.go_to(rid, 0, 2)
    assert pos(rid) == (0, 2)
    for step, slide in [(0, 3), (1, 2), (0, -1), (2, None), (-1, None)]:
        with pytest.raises(ValueError):
            runs.go_to(rid, step, slide)
    assert pos(rid) == (0, 2)


def test_access_rules():
    following = {"status": "live", "current_step": 2, "stretch_first": None, "stretch_last": None}
    assert [runs.access(following, p) for p in range(4)] == ["review", "review", "open", "locked"]
    stretch = {**following, "stretch_first": 1, "stretch_last": 2}
    assert [runs.access(stretch, p) for p in range(4)] == ["review", "open", "open", "locked"]
    assert runs.access({**following, "status": "ended"}, 3) == "review"
    here = (1, 2)
    assert runs.view_position(stretch, None, None) == 1 and runs.view_position(stretch, 3, here) == 3
    assert runs.view_position(stretch, 0, here) == 1 and runs.view_position(stretch, 4, here) == 1
    assert runs.view_position(following, 0, here) == 2


def test_a_saved_place_without_bounds_is_ignored():
    stretch = {"status": "live", "current_step": 0, "stretch_first": 1, "stretch_last": 2}
    assert runs.view_position(stretch, 2, None) == 1
    assert runs.view_position(stretch, 2, (1, 3)) == 1
    assert runs.view_position(stretch, 2, (0, 2)) == 1


def test_one_live_run_per_class(world):
    with pytest.raises(errors.Blocked, match="3A already has a live lesson"):
        runs.start(world.tid, world.lid, world.cid)
    # the database refuses it too
    c = db.connect()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            c.execute(
                "INSERT INTO runs (lesson_id, class_id, status, started_at)"
                " VALUES (?, ?, 'live', 'x')", (world.lid, world.cid))
    finally:
        c.close()
    other = classes.create(world.tid, "3B")
    assert runs.start(world.tid, world.lid, other) != world.rid


def test_start_refused_without_steps(world):
    runs.end(world.rid)
    lid = lessons.create(world.tid, "Empty")
    with pytest.raises(errors.Blocked, match="Add a step first"):
        runs.start(world.tid, lid, world.cid)


def test_start_refused_with_lesson_problem(world):
    runs.end(world.rid)
    p = world.tmp_path / "short.pptx"
    make_pptx.build(p, [("T1", ""), ("T2", ""), ("T3", "")])
    decks.begin(world.tid, world.lid, p)
    problem = lessons.problems(world.lid)[0]
    assert problem
    with pytest.raises(errors.Blocked) as e:
        runs.start(world.tid, world.lid, world.cid)
    assert e.value.reason == problem


def test_start_refusal_order(world):
    # no steps wins over a live run in the class
    lid = lessons.create(world.tid, "Empty")
    with pytest.raises(errors.Blocked, match="Add a step first"):
        runs.start(world.tid, lid, world.cid)


def test_other_teachers_run_is_404(world):
    other = teachers.create("t2", "pw")
    with pytest.raises(LookupError):
        runs.get_owned(other, world.rid)
    oc = classes.create(other, "9Z")
    with pytest.raises(LookupError):
        runs.start(other, world.lid, oc)  # not their lesson
    with pytest.raises(LookupError):
        runs.start(world.tid, world.lid, oc)  # not their class
    assert runs.list_for(other) == []


def test_end_and_reopen(world):
    rid = world.rid
    runs.open_stretch(rid, 0, 1)
    runs.end(rid)
    r = row(rid)
    assert r["status"] == "ended" and r["ended_at"] is not None and r["timer_ends_at"] is None
    assert (r["stretch_first"], r["stretch_last"]) == (0, 1)
    assert runs.live_for_class(world.cid) is None
    nxt = runs.start(world.tid, world.lid, world.cid)
    with pytest.raises(errors.Blocked, match="3A already has a live lesson"):
        runs.reopen(rid)
    runs.end(nxt)
    runs.reopen(rid)
    r = row(rid)
    assert r["status"] == "live" and r["ended_at"] is None
    assert (r["stretch_first"], r["stretch_last"]) == (0, 1)


def test_end_clears_the_timer(world):
    from app.services import timers

    timers.set_for_run(world.rid, 60)
    runs.end(world.rid)
    assert row(world.rid)["timer_ends_at"] is None and row(world.rid)["timer_label"] is None


def test_open_stretch_validation(world):
    rid = world.rid
    for first, last in [(-1, 1), (0, 2), (1, 0), (2, 2)]:
        with pytest.raises(ValueError):
            runs.open_stretch(rid, first, last)
    assert row(rid)["stretch_first"] is None
    runs.open_stretch(rid, 0, 1)
    r = row(rid)
    assert (r["stretch_first"], r["stretch_last"]) == (0, 1)


def test_close_stretch_defaults_to_step_after(world):
    runs.end(world.rid)
    lessons.replace_steps(world.tid, world.lid, [
        {"type": "slides", "title": "", "settings": {"first": 1, "last": 1}},
        {"type": "slides", "title": "", "settings": {"first": 2, "last": 2}},
        {"type": "slides", "title": "", "settings": {"first": 3, "last": 3}},
        {"type": "slides", "title": "", "settings": {"first": 4, "last": 5}},
    ])
    rid = runs.start(world.tid, world.lid, world.cid)
    runs.open_stretch(rid, 1, 2)
    runs.close_stretch(rid, None)
    r = row(rid)
    assert (r["current_step"], r["current_slide"]) == (3, 3)
    assert r["stretch_first"] is None and r["stretch_last"] is None
    runs.open_stretch(rid, 2, 3)
    runs.close_stretch(rid, None)  # clamped to the last step
    assert pos(rid) == (3, 3)
    runs.open_stretch(rid, 1, 2)
    runs.close_stretch(rid, 0)
    assert pos(rid) == (0, 0)


def test_close_stretch_without_one_is_refused(world):
    with pytest.raises(errors.Blocked, match="No stretch is open"):
        runs.close_stretch(world.rid, None)


def test_every_write_bumps_rev_once(world):
    from app.services import timers

    rid = world.rid
    seen = [row(rid)["rev"]]

    def step(fn, *a):
        fn(rid, *a)
        seen.append(row(rid)["rev"])

    step(runs.move, "next", (0, 0))
    step(runs.go_to, 1, None)
    step(runs.open_stretch, 0, 1)
    step(timers.set_for_run, 60)
    step(timers.extend, 30)
    step(timers.clear)
    step(runs.close_stretch, None)
    step(runs.end)
    step(runs.reopen)
    assert seen == list(range(10))


def test_refused_writes_bump_nothing(world):
    from app.services import timers

    rid = world.rid
    before = row(rid)
    for call, exc in [
        (lambda: runs.move(rid, "next", (9, 9)), errors.Blocked),
        (lambda: runs.move(rid, "back", (0, 0)), errors.Blocked),
        (lambda: runs.go_to(rid, 5, None), ValueError),
        (lambda: runs.open_stretch(rid, 1, 0), ValueError),
        (lambda: runs.close_stretch(rid, None), errors.Blocked),
        (lambda: timers.set_for_run(rid, 5), ValueError),
        (lambda: timers.extend(rid, 7201), ValueError),
        (lambda: runs.reopen(rid), type(None)),  # already live: nothing to do
    ]:
        if exc is type(None):
            call()
        else:
            with pytest.raises(exc):
                call()
    assert tuple(row(rid)) == tuple(before)


def test_upload_refused_while_live(world):
    p = world.tmp_path / "again.pptx"
    make_pptx.build(p, [("T1", "")])
    with pytest.raises(errors.Blocked, match="End the live lesson before changing its slides"):
        decks.begin(world.tid, world.lid, p)
    assert decks.view(world.lid)["slide_count"] == 5
    runs.end(world.rid)
    decks.begin(world.tid, world.lid, p)
    assert decks.view(world.lid)["slide_count"] == 1


def test_steps_refused_while_live(world):
    items = [{"type": "slides", "title": "", "settings": {"first": 1, "last": 2}}]
    with pytest.raises(errors.Blocked, match="End the live lesson before changing its steps"):
        lessons.replace_steps(world.tid, world.lid, items)
    assert len(lessons.steps(world.lid)) == 2
    runs.end(world.rid)
    assert len(lessons.replace_steps(world.tid, world.lid, items)) == 1


def test_live_check_covers_any_class_running_the_lesson(world):
    other = classes.create(world.tid, "3B")
    second = runs.start(world.tid, world.lid, other)
    runs.end(world.rid)
    with pytest.raises(errors.Blocked):
        lessons.replace_steps(world.tid, world.lid, [])
    runs.end(second)
    lessons.replace_steps(world.tid, world.lid, [])


def test_list_for_and_live_run_id_on_classes(world):
    assert classes.list_for(world.tid)[0]["live_run_id"] == world.rid
    other = classes.create(world.tid, "3B")
    by_name = {c["name"]: c["live_run_id"] for c in classes.list_for(world.tid)}
    assert by_name == {"3A": world.rid, "3B": None}
    runs.end(world.rid)
    assert classes.list_for(world.tid)[0]["live_run_id"] is None
    second = runs.start(world.tid, world.lid, other)
    live = runs.list_for(world.tid, live_only=True)
    assert [r["id"] for r in live] == [second]
    assert set(live[0]) == {"id", "lesson_id", "lesson_title", "class_id", "class_name", "started_at"}
    assert [r["id"] for r in runs.list_for(world.tid)] == [second, world.rid]


def _shrink_steps(world):
    runs.end(world.rid)
    lessons.replace_steps(world.tid, world.lid, [
        {"type": "slides", "title": "", "settings": {"first": 1, "last": 2}}])


def test_reopen_reseats_a_position_the_edited_lesson_no_longer_has(world):
    runs.go_to(world.rid, 1, 4)
    runs.open_stretch(world.rid, 1, 1)
    _shrink_steps(world)
    runs.reopen(world.rid)
    r = row(world.rid)
    assert r["status"] == "live"
    assert (r["current_step"], r["current_slide"]) == (0, 1)
    assert r["stretch_first"] is None and r["stretch_last"] is None


def test_reopen_keeps_a_stretch_that_still_fits(world):
    runs.open_stretch(world.rid, 0, 1)
    runs.end(world.rid)
    runs.reopen(world.rid)
    assert (row(world.rid)["stretch_first"], row(world.rid)["stretch_last"]) == (0, 1)


def test_reopen_is_refused_for_a_lesson_problem(world):
    runs.end(world.rid)
    p = world.tmp_path / "short.pptx"
    make_pptx.build(p, [("T1", ""), ("T2", ""), ("T3", "")])
    decks.begin(world.tid, world.lid, p)
    problem = lessons.problems(world.lid)[0]
    with pytest.raises(errors.Blocked) as e:
        runs.reopen(world.rid)
    assert e.value.reason == problem
    assert row(world.rid)["status"] == "ended"


def test_reopen_is_refused_while_the_deck_is_converting(world):
    runs.end(world.rid)
    c = db.connect()
    try:
        c.execute("UPDATE decks SET status = 'converting' WHERE lesson_id = ?", (world.lid,))
    finally:
        c.close()
    with pytest.raises(errors.Blocked, match="deck isn't ready"):
        runs.reopen(world.rid)
    assert row(world.rid)["status"] == "ended" and row(world.rid)["rev"] == 1


def test_reopen_is_refused_without_steps(world):
    runs.end(world.rid)
    lessons.replace_steps(world.tid, world.lid, [])
    with pytest.raises(errors.Blocked, match="Add a step first"):
        runs.reopen(world.rid)


def test_reopen_gate_order_matches_start(world):
    runs.end(world.rid)
    runs.start(world.tid, world.lid, world.cid)  # the class is busy again
    # a live run blocks edits, so check the class refusal on its own
    with pytest.raises(errors.Blocked, match="3A already has a live lesson"):
        runs.reopen(world.rid)


def _force(rid, **cols):
    c = db.connect()
    try:
        for k, v in cols.items():
            c.execute(f"UPDATE runs SET {k} = ? WHERE id = ?", (v, rid))
    finally:
        c.close()


def test_back_never_indexes_outside_the_steps(world):
    _force(world.rid, current_step=7, current_slide=40)
    for direction in ("back", "next"):
        with pytest.raises(errors.Blocked):
            runs.move(world.rid, direction, expected=(7, 40))
    assert row(world.rid)["rev"] == 0


def test_close_stretch_with_no_steps_is_blocked_not_an_error(world):
    runs.open_stretch(world.rid, 0, 1)
    c = db.connect()
    try:
        c.execute("DELETE FROM steps WHERE lesson_id = ?", (world.lid,))
    finally:
        c.close()
    with pytest.raises(errors.Blocked):
        runs.close_stretch(world.rid, None)


# --- late writes: the run a class may still write to --------------------------------------------


def test_writable_for_class_is_the_live_run(world):
    assert runs.GRACE_S == 10
    assert runs.writable_for_class(world.cid)["id"] == world.rid


def test_writable_for_class_keeps_an_ended_run_for_ten_seconds(world, clock):
    clock(0)
    runs.end(world.rid)
    for t in (9, 10):
        clock(t)
        assert runs.writable_for_class(world.cid)["id"] == world.rid
    clock(11)
    assert runs.writable_for_class(world.cid) is None


def test_writable_for_class_prefers_the_live_run(world, clock):
    clock(0)
    runs.end(world.rid)
    clock(2)
    second = runs.start(world.tid, world.lid, world.cid)
    assert runs.writable_for_class(world.cid)["id"] == second


def test_writable_for_class_is_the_last_run_to_end(world, clock):
    first = world.rid
    clock(0)
    runs.end(first)
    second = runs.start(world.tid, world.lid, world.cid)
    clock(1)
    runs.end(second)
    clock(2)
    runs.reopen(first)
    clock(3)
    runs.end(first)  # the older run ended last
    clock(12)
    assert runs.writable_for_class(world.cid)["id"] == first
    clock(14)
    assert runs.writable_for_class(world.cid) is None


def test_writable_for_class_without_runs_is_none(world):
    other = classes.create(world.tid, "3B")
    assert runs.writable_for_class(other) is None
