import pytest

from app import db
from app.services import runs, timers


def timer(rid):
    c = db.connect()
    try:
        r = c.execute("SELECT timer_ends_at, timer_label FROM runs WHERE id = ?", (rid,)).fetchone()
    finally:
        c.close()
    return r["timer_ends_at"], r["timer_label"]


def test_limits():
    assert (timers.MIN_SECONDS, timers.MAX_SECONDS) == (10, 7200)


def test_set_uses_default_label_and_an_absolute_end(world):
    db.set_clock(lambda: "2030-01-01T00:00:00Z")
    ends = timers.set_for_run(world.rid, 300)
    assert ends == "2030-01-01T00:05:00Z"
    assert timer(world.rid) == (ends, "Timer")
    assert timers.set_for_run(world.rid, 10) == "2030-01-01T00:00:10Z"  # replaces


@pytest.mark.parametrize("bad", [9, 0, -5, 7201])
def test_out_of_range_is_value_error(world, bad):
    with pytest.raises(ValueError):
        timers.set_for_run(world.rid, bad)
    with pytest.raises(ValueError):
        timers.extend(world.rid, bad)
    assert timer(world.rid) == (None, None)


def test_extend_adds_to_the_running_timer(world):
    db.set_clock(lambda: "2030-01-01T00:00:00Z")
    first = timers.set_for_run(world.rid, 300)
    assert first == "2030-01-01T00:05:00Z"
    assert timers.extend(world.rid, 120) == "2030-01-01T00:07:00Z"


def test_extend_with_no_timer_or_an_ended_one_counts_from_now(world):
    db.set_clock(lambda: "2030-01-01T00:00:00Z")
    assert timers.extend(world.rid, 120) == "2030-01-01T00:02:00Z"
    assert timer(world.rid)[1] == "Timer"
    db.set_clock(lambda: "2030-01-01T01:00:00Z")  # it rang long ago
    assert timers.extend(world.rid, 120) == "2030-01-01T01:02:00Z"


def test_clear(world):
    timers.set_for_run(world.rid, 60)
    timers.clear(world.rid)
    assert timer(world.rid) == (None, None)


def test_unknown_run_is_lookup_error():
    for call in (lambda: timers.set_for_run(999, 60), lambda: timers.extend(999, 60),
                 lambda: timers.clear(999)):
        with pytest.raises(LookupError):
            call()


def test_timer_end_locks_nothing(world):
    def row():
        c = db.connect()
        try:
            return c.execute("SELECT * FROM runs WHERE id = ?", (world.rid,)).fetchone()
        finally:
            c.close()

    db.set_clock(lambda: "2030-01-01T00:00:00Z")
    timers.set_for_run(world.rid, 10)
    db.set_clock(lambda: "2030-01-01T00:10:00Z")  # ten minutes after it rang
    assert timers.ended(row()["timer_ends_at"])
    runs.move(world.rid, "next", expected=(0, 0))
    assert (row()["current_step"], row()["current_slide"]) == (0, 1)
    assert runs.access(row(), 0) == "open"
    runs.open_stretch(world.rid, 0, 1)
    assert (row()["stretch_first"], row()["stretch_last"]) == (0, 1)
    assert runs.access(row(), 0) == "open" and runs.access(row(), 1) == "open"
    runs.close_stretch(world.rid, None)
    assert row()["stretch_first"] is None and row()["current_step"] == 1
    assert runs.access(row(), 1) == "open"
    runs.go_to(world.rid, 0, 0)
    assert (row()["current_step"], row()["current_slide"]) == (0, 0)
    assert runs.access(row(), 0) == "open" and runs.access(row(), 1) == "locked"


def test_timer_refused_on_an_ended_run(world):
    from app.core import errors

    runs.end(world.rid)
    with pytest.raises(errors.Blocked):
        timers.set_for_run(world.rid, 60)


def test_extend_never_takes_the_time_remaining_past_two_hours(world):
    db.set_clock(lambda: "2030-01-01T00:00:00Z")
    assert timers.set_for_run(world.rid, 7200) == "2030-01-01T02:00:00Z"
    assert timers.extend(world.rid, 120) == "2030-01-01T02:00:00Z"
    assert timer(world.rid)[0] == "2030-01-01T02:00:00Z"
    db.set_clock(lambda: "2030-01-01T00:10:00Z")  # 1h50 left: +10 min fits, +30 min is capped
    assert timers.extend(world.rid, 600) == "2030-01-01T02:10:00Z"
    assert timers.extend(world.rid, 1800) == "2030-01-01T02:10:00Z"
