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
