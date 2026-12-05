import pytest

from app import db
from app.core.errors import Blocked
from app.services import convert, decks, files, jobs, lessons, teachers
from app.services.convert import ConvertError
from fixtures import make_pptx

pytestmark = pytest.mark.usefixtures("fake_convert")


def _pptx(tmp_path, n, name="d.pptx"):
    p = tmp_path / name
    make_pptx.build(p, [(f"T{i}", f"note {i}") for i in range(1, n + 1)])
    return p


@pytest.fixture
def lesson():
    tid = teachers.create("t1", "pw")
    return tid, lessons.create(tid, "L")


def test_begin_converts_and_stores_slides(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))
    v = decks.view(lid)
    assert (v["status"], v["error"], v["slide_count"]) == ("ready", None, 3)
    assert [s["position"] for s in v["slides"]] == [1, 2, 3]
    assert v["slides"][1]["notes"] == "note 2"
    sha = v["slides"][0]["image"].rsplit("/", 1)[1]
    assert files.path_of(sha).read_bytes()[:4] == b"\x89PNG"
    assert files.mime_of(sha) == "image/png"


def test_no_deck_views_as_none(lesson):
    assert decks.view(lesson[1]) is None


def test_conversion_failure_shows_error(tmp_path, lesson):
    tid, lid = lesson

    def boom(path, workdir):
        raise ConvertError("x")

    convert.set_converter(boom)
    job_id = decks.begin(tid, lid, _pptx(tmp_path, 2))  # the job swallows the error: it is data
    assert jobs.status(job_id)["status"] == "failed" and jobs.status(job_id)["error"] == "x"
    v = decks.view(lid)
    assert (v["status"], v["error"], v["slides"]) == ("failed", "x", [])


def test_unexpected_failure_uses_generic_message(tmp_path, lesson):
    tid, lid = lesson

    def boom(path, workdir):
        raise RuntimeError("secret internals")

    convert.set_converter(boom)
    decks.begin(tid, lid, _pptx(tmp_path, 2))
    v = decks.view(lid)
    assert v["status"] == "failed" and v["error"] == "The conversion failed unexpectedly"


def test_reupload_keeps_old_slides_visible_until_new_land(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))
    seen = {}

    def spy(path, workdir):
        seen.update(decks.view(lid))  # mid-conversion view
        return convert.fake_converter(path, workdir)

    convert.set_converter(spy)
    decks.begin(tid, lid, _pptx(tmp_path, 2, "e.pptx"))
    assert seen["status"] == "converting" and len(seen["slides"]) == 3
    assert decks.view(lid)["slide_count"] == 2


def test_failed_reupload_leaves_deck_failed_without_slides(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))

    def boom(path, workdir):
        raise ConvertError("bad file")

    convert.set_converter(boom)
    decks.begin(tid, lid, _pptx(tmp_path, 2, "e.pptx"))
    v = decks.view(lid)
    assert (v["status"], v["slides"], v["slide_count"]) == ("failed", [], 0)


def test_reupload_while_converting_is_blocked(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 1))
    with db.transaction() as conn:
        conn.execute("UPDATE decks SET status = 'converting'")
    with pytest.raises(Blocked, match="still converting"):
        decks.begin(tid, lid, _pptx(tmp_path, 2, "e.pptx"))


def test_busy_job_restores_the_deck_row(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))
    before = decks.view(lid)
    with db.transaction() as conn:
        deck_id = conn.execute("SELECT id FROM decks").fetchone()["id"]
        conn.execute(
            "INSERT INTO jobs (kind, subject_id, status, created_at) VALUES ('deck', ?, 'running', ?)",
            (deck_id, db.now()),
        )
    with pytest.raises(Blocked):
        decks.begin(tid, lid, _pptx(tmp_path, 2, "e.pptx"))
    assert decks.view(lid) == before


def test_begin_refuses_another_teachers_lesson(tmp_path, lesson):
    other = teachers.create("t2", "pw")
    with pytest.raises(LookupError):
        decks.begin(other, lesson[1], _pptx(tmp_path, 1))
    assert decks.view(lesson[1]) is None


def _set_converting():
    with db.transaction() as conn:
        conn.execute("UPDATE decks SET status = 'converting'")


def test_orphaned_converting_deck_fails_and_accepts_a_new_upload(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))
    _set_converting()  # a restart killed the job; the deck row still says converting
    assert decks.fail_orphans() == 1
    v = decks.view(lid)
    assert v["status"] == "failed" and v["slides"] == [] and v["slide_count"] == 0
    assert v["error"] == "The server restarted during the conversion. Upload the deck again."
    decks.begin(tid, lid, _pptx(tmp_path, 2, "e.pptx"))
    assert decks.view(lid)["status"] == "ready"


def test_fail_orphans_leaves_a_deck_with_a_running_job(tmp_path, lesson):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))
    _set_converting()
    with db.transaction() as conn:
        deck_id = conn.execute("SELECT id FROM decks").fetchone()["id"]
        conn.execute(
            "INSERT INTO jobs (kind, subject_id, status, created_at) VALUES ('deck', ?, 'running', ?)",
            (deck_id, db.now()),
        )
    assert decks.fail_orphans() == 0
    assert decks.view(lid)["status"] == "converting"


def test_non_busy_error_from_jobs_start_restores_the_deck(tmp_path, lesson, monkeypatch):
    tid, lid = lesson
    decks.begin(tid, lid, _pptx(tmp_path, 3))
    before = decks.view(lid)

    def boom(*a, **k):
        raise OSError("pool is gone")

    monkeypatch.setattr(jobs, "start", boom)
    with pytest.raises(OSError):
        decks.begin(tid, lid, _pptx(tmp_path, 2, "e.pptx"))
    assert decks.view(lid) == before
