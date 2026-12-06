import json
from datetime import timedelta

import pytest

from app import db
from app.core.errors import Blocked
from app.services import lessons, members, runs, students


@pytest.fixture
def sid(world):
    return students.add(world.cid, "Aisha")


def _row(rid, sid):
    c = db.connect()
    try:
        return c.execute(
            "SELECT * FROM run_members WHERE run_id = ? AND student_id = ?", (rid, sid)
        ).fetchone()
    finally:
        c.close()


def _run_rev(rid):
    c = db.connect()
    try:
        return c.execute("SELECT rev FROM runs WHERE id = ?", (rid,)).fetchone()["rev"]
    finally:
        c.close()


def test_first_touch_inserts_the_member(world, sid, clock_at):
    db.set_clock(lambda: clock_at(timedelta(0)))
    members.touch(world.rid, sid)
    r = _row(world.rid, sid)
    assert r["position"] is None and r["rev"] == 0 and r["opened_json"] == "[]"
    assert r["joined_at"] == r["last_seen_at"] == clock_at(timedelta(0))


def test_heartbeat_writes_at_most_every_five_seconds(world, sid, clock_at, monkeypatch):
    t = [0]
    db.set_clock(lambda: clock_at(timedelta(seconds=t[0])))
    members.touch(world.rid, sid)
    first = _row(world.rid, sid)["last_seen_at"]
    writes = []
    real = db.transaction
    monkeypatch.setattr(db, "transaction", lambda: (writes.append(1), real())[1])
    for t[0] in (1, 2, 4):
        members.touch(world.rid, sid)
    assert writes == [] and _row(world.rid, sid)["last_seen_at"] == first
    t[0] = 5
    members.touch(world.rid, sid)
    assert len(writes) == 1
    assert _row(world.rid, sid)["last_seen_at"] == clock_at(timedelta(seconds=5))


def test_touch_never_bumps_a_revision(world, sid, clock_at):
    db.set_clock(lambda: clock_at(timedelta(0)))
    members.touch(world.rid, sid)
    db.set_clock(lambda: clock_at(timedelta(seconds=60)))
    members.touch(world.rid, sid)
    assert _row(world.rid, sid)["rev"] == 0 and _run_rev(world.rid) == 0


def test_move_self_outside_stretch_is_blocked(world, sid):
    members.touch(world.rid, sid)
    with pytest.raises(Blocked, match="Your teacher is leading right now"):
        members.move_self(world.rid, sid, 0)
    assert _row(world.rid, sid)["rev"] == 0


def test_move_self_inside_stretch_bumps_member_rev_once(world, sid):
    runs.open_stretch(world.rid, 0, 1)
    members.touch(world.rid, sid)
    before = _run_rev(world.rid)
    members.move_self(world.rid, sid, 1)
    r = _row(world.rid, sid)
    assert r["position"] == 1 and r["rev"] == 1 and r["last_activity_at"] is not None
    assert _run_rev(world.rid) == before
    assert members.snapshot(world.rid, sid) == {"rev": 1, "position": 1, "bounds": [0, 1], "opened": []}


def test_move_self_to_done(world, sid):
    runs.open_stretch(world.rid, 0, 1)
    members.touch(world.rid, sid)
    members.move_self(world.rid, sid, 2)  # last + 1
    assert members.snapshot(world.rid, sid)["position"] == 2


def test_move_self_outside_range_is_value_error_and_changes_nothing(world, sid):
    runs.open_stretch(world.rid, 1, 1)
    members.touch(world.rid, sid)
    for bad in (0, 3, -1):
        with pytest.raises(ValueError):
            members.move_self(world.rid, sid, bad)
    assert _row(world.rid, sid)["rev"] == 0


def test_reopening_a_stretch_keeps_positions(world, sid):
    runs.open_stretch(world.rid, 0, 1)
    members.touch(world.rid, sid)
    members.move_self(world.rid, sid, 1)
    runs.close_stretch(world.rid)
    assert members.snapshot(world.rid, sid)["position"] == 1
    runs.open_stretch(world.rid, 0, 1)
    run = runs.live_for_class(world.cid)
    pos = members.snapshot(world.rid, sid)["position"]
    bounds = tuple(members.snapshot(world.rid, sid)["bounds"])
    assert pos == 1 and runs.view_position(run, pos, bounds) == 1


def test_opened_is_sorted_deduplicated_and_idempotent(world, sid):
    a, b = (s["id"] for s in lessons.steps(world.lid))
    runs.open_stretch(world.rid, 0, 1)
    members.touch(world.rid, sid)
    members.opened(world.rid, sid, b)
    members.opened(world.rid, sid, a)
    assert _row(world.rid, sid)["rev"] == 2
    members.opened(world.rid, sid, a)
    r = _row(world.rid, sid)
    assert r["rev"] == 2 and json.loads(r["opened_json"]) == sorted([a, b])
    assert members.snapshot(world.rid, sid)["opened"] == sorted([a, b])
    assert r["last_activity_at"] is not None


def test_opened_rejects_a_step_outside_the_lesson(world, sid):
    members.touch(world.rid, sid)
    with pytest.raises(LookupError):
        members.opened(world.rid, sid, 99999)
    assert _row(world.rid, sid)["rev"] == 0


def _view(world, sid):
    run = runs.live_for_class(world.cid)
    me = members.snapshot(world.rid, sid)
    return runs.view_position(run, me["position"], tuple(me["bounds"]) if me["bounds"] else None)


@pytest.fixture
def seven(with_steps):
    """Seven one-slide steps, so stretches can overlap."""
    return with_steps(7)


def test_a_place_saved_under_other_bounds_is_ignored(seven):
    sid = students.add(seven.cid, "Aisha")
    runs.open_stretch(seven.rid, 4, 6)
    members.move_self(seven.rid, sid, 5)
    assert members.snapshot(seven.rid, sid)["bounds"] == [4, 6]
    runs.close_stretch(seven.rid)
    runs.open_stretch(seven.rid, 2, 6)
    assert _view(seven, sid) == 2


def test_reopening_the_same_stretch_returns_the_saved_place(seven):
    sid = students.add(seven.cid, "Aisha")
    runs.open_stretch(seven.rid, 2, 4)
    members.move_self(seven.rid, sid, 3)
    runs.close_stretch(seven.rid)
    runs.open_stretch(seven.rid, 2, 4)
    assert _view(seven, sid) == 3


def test_done_is_kept_for_the_same_stretch(seven):
    sid = students.add(seven.cid, "Aisha")
    runs.open_stretch(seven.rid, 2, 4)
    members.move_self(seven.rid, sid, 5)  # done
    runs.close_stretch(seven.rid, 0)
    runs.open_stretch(seven.rid, 2, 4)
    assert _view(seven, sid) == 5
    runs.close_stretch(seven.rid, 0)
    runs.open_stretch(seven.rid, 5, 6)  # step 5 is real in a later stretch: not "done" here
    assert _view(seven, sid) == 5 and members.snapshot(seven.rid, sid)["bounds"] == [2, 4]
    runs.close_stretch(seven.rid, 0)
    runs.open_stretch(seven.rid, 3, 6)
    assert _view(seven, sid) == 3


def test_step_access_gives_position_and_access(seven):
    ids = [s["id"] for s in lessons.steps(seven.lid)]
    run = runs.live_for_class(seven.cid)
    c = db.connect()
    try:
        assert members.step_access(c, run, ids[0]) == (0, "open")
        assert members.step_access(c, run, ids[2]) == (2, "locked")
        with pytest.raises(LookupError):
            members.step_access(c, run, 99999)
    finally:
        c.close()
