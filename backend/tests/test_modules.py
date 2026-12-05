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
    assert list(modules.REGISTRY) == ["slides"]
    m = modules.get("slides")
    assert (m.type, m.label, m.tracks_activity) == ("slides", "Slides", False)
    with pytest.raises(ValueError, match="Unknown step type"):
        modules.get("quiz")


def test_slides_summary_counts_students_who_reached_the_step():
    m = modules.get("slides")
    assert m.summary(["viewed", "not_started", "done"], 5) == {"viewed": 2, "of": 5}
