"""The admin's database download: a consistent copy, admin only."""

import re
import sqlite3
import tempfile

URL = "/api/teacher/backup"


def test_backup_is_a_consistent_copy(teacher_client, tmp_path):
    cid = teacher_client.post("/api/teacher/classes", json={"name": "3A"}).json()["id"]
    r = teacher_client.get(URL)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/vnd.sqlite3"
    assert re.fullmatch(
        r'attachment; filename="tlp-\d{8}-\d{4}\.sqlite"', r.headers["content-disposition"]
    )
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes(r.content)
    c = sqlite3.connect(copy)
    try:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("SELECT name FROM classes WHERE id = ?", (cid,)).fetchone() == ("3A",)
    finally:
        c.close()

def test_backup_leaves_no_temporary_file_behind(teacher_client, tmp_path, monkeypatch):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    r = teacher_client.get(URL)
    assert r.status_code == 200 and len(r.content) > 0
    assert list(scratch.iterdir()) == []

def test_backup_is_admin_only(helper_client):
    assert helper_client.get(URL).status_code == 403

def test_backup_needs_a_token(client):
    assert client.get(URL).status_code == 401
