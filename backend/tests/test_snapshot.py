from app import db
from app.services import classes, runs, snapshot, timers


def test_snapshot_is_cached_by_rev(world):
    a = snapshot.run(world.rid)
    assert snapshot.run(world.rid) is a
    timers.set_for_run(world.rid, 60)
    b = snapshot.run(world.rid)
    assert b is not a and b["timer"] is not None and b["rev"] == 1


def test_reused_run_id_never_hits_the_old_entry(world):
    runs.move(world.rid, "next", expected=(0, 0))
    old = snapshot.run(world.rid)
    assert old["current_slide"] == 1 and old["rev"] == 1
    classes.delete(world.tid, world.cid)
    cid = classes.create(world.tid, "3B")
    new_id = runs.start(world.tid, world.lid, cid)
    assert new_id != world.rid  # AUTOINCREMENT: a deleted id is never handed out again


def test_cache_entry_is_checked_against_started_at(world):
    """Even where an id is reused (a database made before AUTOINCREMENT), same rev and a
    different run must rebuild."""
    runs.move(world.rid, "next", expected=(0, 0))
    snapshot.run(world.rid)  # cached at rev 1
    c = db.connect()
    try:
        c.execute(
            "UPDATE runs SET started_at = '2031-01-01T00:00:00Z', current_slide = 2 WHERE id = ?",
            (world.rid,),
        )
    finally:
        c.close()
    assert snapshot.run(world.rid)["current_slide"] == 2


def test_snapshot_without_a_handout(world):
    snap = snapshot.run(world.rid)
    assert snap["handout"] is None and snap["answers_released"] is False


def test_snapshot_carries_the_handout_version_and_release(with_handout):
    from app.services import answers

    w = with_handout()
    before = snapshot.run(w.rid)
    assert before["handout"] == {"version": w.handout["version"]} == {"version": 1}
    assert before["answers_released"] is False
    answers.release(w.rid)
    after = snapshot.run(w.rid)
    assert after is not before and after["rev"] == before["rev"] + 1
    assert after["answers_released"] is True


def test_snapshot_never_carries_an_answer(with_handout):
    from app.services import answers
    from docx_fixtures import two_blanks

    w = with_handout(two_blanks("zebracorn", "quokkaline"))
    for released in (False, True):
        if released:
            answers.release(w.rid)
        snap = snapshot.run(w.rid)
        assert snap["handout"] is not None and snap["answers_released"] is released
        raw = str(snap).casefold()
        assert "zebracorn" not in raw and "quokkaline" not in raw
