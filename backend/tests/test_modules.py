import pytest

from app import modules
from app.modules import LessonContext


def test_slides_range_validated_against_deck():
    m = modules.get("slides")
    assert m.validate({"first": 2, "last": 4}, LessonContext(slide_count=10)) == {"first": 2, "last": 4}
    with pytest.raises(ValueError, match="Upload the slides first"):
        m.validate({"first": 1, "last": 1}, LessonContext(slide_count=None))
    with pytest.raises(ValueError):
        m.validate({"first": 5, "last": 4}, LessonContext(slide_count=10))


@pytest.mark.parametrize("bad", [
    {"first": 0, "last": 2}, {"first": 1, "last": 11}, {"first": "1", "last": 2},
    {"first": True, "last": 2}, {"first": 1}, {},
])
def test_slides_rejects_bad_ranges(bad):
    with pytest.raises(ValueError):
        modules.get("slides").validate(bad, LessonContext(slide_count=10))


def test_registry_is_the_one_place_types_live():
    assert list(modules.REGISTRY) == ["slides", "interactive"]
    m = modules.get("slides")
    assert (m.type, m.label, m.tracks_activity, m.stuck_needs_report) == (
        "slides", "Slides", False, False)
    i = modules.get("interactive")
    assert (i.type, i.label, i.tracks_activity, i.stuck_needs_report) == (
        "interactive", "Interactive", True, True)
    with pytest.raises(ValueError, match="Unknown step type"):
        modules.get("quiz")


def _cell(status, progress=None, score=None, max=None, seconds=0):  # noqa: A002 - the cell's key
    return {"status": status, "progress": progress, "score": score, "max": max, "seconds": seconds}


def test_slides_summary_counts_students_who_reached_the_step():
    m = modules.get("slides")
    cells = [_cell("opened"), _cell("not_started"), _cell("done"), _cell("in_progress")]
    assert m.summary(cells, 5) == {"viewed": 3, "of": 5}


# --- the interactive step -----------------------------------------------------------------------

HTML_SHA = "a" * 64
PNG_SHA = "b" * 64
MIMES = {HTML_SHA: "text/html", PNG_SHA: "image/png"}
CTX = LessonContext(slide_count=None, file_mime=MIMES.get)
UPLOAD = "Upload the interactive's HTML file"


def test_context_knows_no_files_unless_told():
    assert LessonContext(slide_count=3).file_mime(HTML_SHA) is None


def test_interactive_needs_an_uploaded_html_file():
    m = modules.get("interactive")
    assert m.validate({"file": HTML_SHA, "name": "angles.html"}, CTX) == {
        "file": HTML_SHA, "name": "angles.html"}
    for bad in (
        {"name": "angles.html"},                       # no file
        {"file": None, "name": "angles.html"},
        {"file": "", "name": "angles.html"},
        {"file": PNG_SHA, "name": "angles.html"},      # a picture, not a page
        {"file": "c" * 64, "name": "angles.html"},     # no such file
        {"file": HTML_SHA.upper(), "name": "a.html"},  # not how a sha is written
        {"file": HTML_SHA[:63], "name": "a.html"},
        {"file": 5, "name": "a.html"},
    ):
        with pytest.raises(ValueError, match=UPLOAD):
            m.validate(bad, CTX)
    for bad in (None, "x", [HTML_SHA]):
        with pytest.raises(ValueError, match=UPLOAD):
            m.validate(bad, CTX)


def test_interactive_name_is_1_to_120_characters_trimmed():
    m = modules.get("interactive")
    ok = m.validate({"file": HTML_SHA, "name": "  " + "n" * 120 + " "}, CTX)
    assert ok == {"file": HTML_SHA, "name": "n" * 120}
    for bad in ("", "   ", "n" * 121, None, 5):
        with pytest.raises(ValueError, match="name"):
            m.validate({"file": HTML_SHA, "name": bad}, CTX)
    with pytest.raises(ValueError, match="name"):
        m.validate({"file": HTML_SHA}, CTX)


def test_interactive_settings_carry_nothing_else():
    m = modules.get("interactive")
    out = m.validate({"file": HTML_SHA, "name": "a.html", "secret": 1}, CTX)
    assert out == {"file": HTML_SHA, "name": "a.html"}


def test_interactive_problem_when_its_file_is_gone():
    m = modules.get("interactive")
    assert m.problem({"file": HTML_SHA, "name": "a.html"}, CTX, 2) is None
    gone = LessonContext(slide_count=None)
    assert m.problem({"file": HTML_SHA, "name": "a.html"}, gone, 2) == (
        "Step 2's interactive file is missing")
    assert m.problem({}, CTX, 4) == "Step 4's interactive file is missing"


def test_interactive_summary_counts_done_and_averages_scores():
    m = modules.get("interactive")
    cells = [
        _cell("done", progress=1.0, score=7, max=10),
        _cell("in_progress", progress=0.5, score=1, max=2),
        _cell("in_progress", progress=0.2),
        _cell("opened"),
        _cell("not_started"),
    ]
    # (70% + 50%) / 2 students with a score
    assert m.summary(cells, 5) == {"done": 1, "of": 5, "mean_score_pct": 60}
    assert m.summary([_cell("done", score=2, max=3)], 1)["mean_score_pct"] == 67
    assert m.summary([_cell("done", score=1, max=8)], 1)["mean_score_pct"] == 13  # 12.5 rounds up


def test_interactive_summary_without_scores():
    m = modules.get("interactive")
    assert m.summary([_cell("done"), _cell("opened")], 2) == {
        "done": 1, "of": 2, "mean_score_pct": None}
    assert m.summary([], 0) == {"done": 0, "of": 0, "mean_score_pct": None}
