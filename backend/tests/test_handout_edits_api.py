import pytest

from test_handouts_api import _put, lid  # noqa: F401
from docx_fixtures import sample_handout  # noqa: F401


def _base(lid):
    return f"/api/teacher/lessons/{lid}/handout"


def test_patch_blank_and_unblank_over_http(teacher_client, lid):
    view = _put(teacher_client, lid).json()
    bid = view["blanks"][0]["id"]
    r = teacher_client.patch(f"{_base(lid)}/blanks/{bid}", json={"answers": ["a", "A"], "match_case": True})
    assert r.status_code == 200
    assert r.json()["blanks"][0]["answers"] == ["a", "A"]
    assert teacher_client.patch(f"{_base(lid)}/blanks/{bid}", json={"answers": [str(i) for i in range(11)]}).status_code == 422
    r = teacher_client.delete(f"{_base(lid)}/blanks/{bid}")
    assert r.status_code == 200 and bid not in [b["id"] for b in r.json()["blanks"]]
    assert teacher_client.delete(f"{_base(lid)}/blanks/{bid}").status_code == 404


def test_slides_and_make_blank_over_http(teacher_client, lid):
    view = _put(teacher_client, lid).json()
    sid = view["sections"][1]["id"]
    r = teacher_client.put(f"{_base(lid)}/sections/{sid}/slides", json={"slides": [1]})
    assert r.status_code == 422 and r.json()["detail"] == "Upload the slides first"
    run = view["sections"][1]["blocks"][1]["runs"][0]
    r = teacher_client.post(
        f"{_base(lid)}/blanks", json={"section_id": sid, "run_id": run["id"], "start": 0, "end": 0}
    )
    assert r.status_code == 422 and r.json()["detail"] == "Select a word first"
    r = teacher_client.post(
        f"{_base(lid)}/blanks", json={"section_id": sid, "run_id": run["id"], "start": 0, "end": 4}
    )
    assert r.status_code == 200 and len(r.json()["blanks"]) == 7
    r = teacher_client.post(
        f"{_base(lid)}/blanks", json={"section_id": 99999, "run_id": 1, "start": 0, "end": 1}
    )
    assert r.status_code == 404


def test_edits_of_another_teachers_lesson_are_404(teacher_client, helper_client, lid):
    view = _put(teacher_client, lid).json()
    bid, sid = view["blanks"][0]["id"], view["sections"][0]["id"]
    assert helper_client.patch(f"{_base(lid)}/blanks/{bid}", json={"match_case": True}).status_code == 404
    assert helper_client.delete(f"{_base(lid)}/blanks/{bid}").status_code == 404
    assert helper_client.put(f"{_base(lid)}/sections/{sid}/slides", json={"slides": []}).status_code == 404
