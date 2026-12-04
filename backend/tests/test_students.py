import re

import pytest

from app.core.errors import Blocked
from app.services import classes, roster, students, teachers
from app.services.roster import RosterError, RosterLine


@pytest.fixture
def class_id():
    tid = teachers.create("t1", "pw")
    return classes.create(tid, "3A")


def test_add_many_clash_with_class_writes_nothing(class_id):
    students.add(class_id, "Aisha Tan")
    with pytest.raises(RosterError):
        students.add_many(class_id, [RosterLine("Ben", ""), RosterLine("AISHA TAN", "")])
    assert [s["name"] for s in students.list_for(class_id)] == ["Aisha Tan"]


def test_add_many_returns_ids_in_order(class_id):
    ids = students.add_many(class_id, [RosterLine("Ben", "B1"), RosterLine("Cara", "")])
    rows = students.list_for(class_id)
    assert [r["id"] for r in rows] == ids
    assert [(r["name"], r["student_ref"]) for r in rows] == [("Ben", "B1"), ("Cara", "")]


def test_pins_are_four_digits(class_id):
    students.add(class_id, "Aisha")
    assert re.fullmatch(r"\d{4}", students.list_for(class_id)[0]["pin"])


def test_random_pin_keeps_leading_zeros(monkeypatch):
    monkeypatch.setattr(students.secrets, "randbelow", lambda n: 7)
    assert students._random_pin() == "0007"


def test_reset_pin_stores_a_new_pin(class_id, monkeypatch):
    pins = iter(["1111", "2222"])
    monkeypatch.setattr(students, "_random_pin", lambda: next(pins))
    sid = students.add(class_id, "Aisha")
    assert students.reset_pin(class_id, sid) == "2222"
    assert students.list_for(class_id)[0]["pin"] == "2222"


def test_reset_pin_clears_the_lock(class_id, conn):
    sid = students.add(class_id, "Aisha")
    conn.execute("UPDATE students SET failed_pins = 5, locked_until = '2999-01-01T00:00:00Z'")
    students.reset_pin(class_id, sid)
    row = students.get(sid)
    assert row["failed_pins"] == 0 and row["locked_until"] is None


def test_unlock_clears_lock_and_count_but_keeps_pin(class_id, conn):
    sid = students.add(class_id, "Aisha")
    pin = students.get(sid)["pin"]
    conn.execute("UPDATE students SET failed_pins = 5, locked_until = '2999-01-01T00:00:00Z'")
    students.unlock(class_id, sid)
    row = students.get(sid)
    assert (row["failed_pins"], row["locked_until"], row["pin"]) == (0, None, pin)


def test_name_is_normalised_and_unique_ignoring_case(class_id):
    students.add(class_id, "  Aisha   Tan ")
    assert students.list_for(class_id)[0]["name"] == "Aisha Tan"
    with pytest.raises(Blocked):
        students.add(class_id, "aisha tan")


def test_bad_names_are_refused(class_id):
    for bad in ["", "   ", "x" * 41]:
        with pytest.raises(ValueError):
            students.add(class_id, bad)


def test_same_name_in_another_class_is_fine(class_id):
    other = classes.create(teachers.create("t2", "pw"), "3B")
    students.add(class_id, "Aisha")
    students.add(other, "Aisha")


def test_remove_and_wrong_class(class_id):
    other = classes.create(teachers.create("t2", "pw"), "3B")
    sid = students.add(class_id, "Aisha")
    for fn in (students.remove, students.reset_pin, students.unlock):
        with pytest.raises(LookupError):
            fn(other, sid)
    students.remove(class_id, sid)
    assert students.list_for(class_id) == []
    assert students.get(sid) is None


def test_deleting_a_class_removes_its_students(class_id):
    sid = students.add(class_id, "Aisha")
    tid = classes.get_owned(1, class_id)["teacher_id"]
    classes.delete(tid, class_id)
    assert students.get(sid) is None


def test_class_clash_message_names_the_teachers_line(class_id):
    students.add(class_id, "Ben")
    lines = roster.parse("Name\n\nAisha\nben\n")
    with pytest.raises(RosterError) as e:
        students.add_many(class_id, lines)
    assert e.value.problems == ["Line 4: ben is already in this class"]


def test_list_for_locked_follows_the_clock_not_the_stored_value(class_id, clock_at):
    from datetime import timedelta

    from app import db

    students.add(class_id, "Aisha")
    code = classes.get_owned(1, class_id)["code"]
    sid = students.list_for(class_id)[0]["id"]
    db.set_clock(lambda: clock_at(timedelta(0)))
    for _ in range(students.MAX_FAILED):
        students.sign_in(code, sid, "x")
    assert students.list_for(class_id)[0]["locked_until"] is not None
    db.set_clock(lambda: clock_at(timedelta(minutes=4, seconds=59)))
    assert students.list_for(class_id)[0]["locked"] is True
    db.set_clock(lambda: clock_at(timedelta(minutes=5, seconds=1)))
    row = students.list_for(class_id)[0]
    assert row["locked"] is False
    assert row["locked_until"] is not None  # stale in the database, not locked in fact


def test_list_for_unlocked_student_is_not_locked(class_id):
    students.add(class_id, "Aisha")
    assert students.list_for(class_id)[0]["locked"] is False
