"""Seed a database for the poll load test: one teacher, N classes of M students, and a lesson
with a fake-converted deck, a handout and an interactive step, with a live run per class.

    TLP_DATABASE_PATH=$PWD/loadtest-data/tlp.sqlite TLP_FILES_DIR=$PWD/loadtest-data/files \\
    TLP_FAKE_CONVERTER=1 TLP_SEED_PASSWORD=... \\
        .venv/bin/python scripts/seed_demo.py --classes 3 --students 40

Run it from `backend/` on the host (the production image holds only `app/`), with no server
running on the same files. The teacher is `loadtest`, with the password from
`TLP_SEED_PASSWORD`; the script refuses to run on a database that already has that teacher. It
prints one line per class (`class_id=.. run_id=.. code=..`) and never prints the password or a
PIN: the load test reads names and PINs from the teacher's API.
"""

import argparse
import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "tests"))  # the test helpers: the .pptx and .docx builders

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import (  # noqa: E402
    classes, decks, files, handouts, jobs, lessons, roster, runs, students, teachers,
)

USERNAME = "loadtest"
INTERACTIVE_HTML = b"<!doctype html><title>Angles</title><p>Drag the arm.</p>"


def seed(n_classes: int, n_students: int, password: str) -> list[dict[str, object]]:
    from docx_fixtures import sample_handout
    from fakes import InlineExecutor
    from fixtures import make_pptx

    if not settings.fake_converter:
        raise SystemExit("set TLP_FAKE_CONVERTER=1: the seed draws placeholder slides")
    conn = db.connect()
    try:
        db.migrate(conn)
    finally:
        conn.close()
    jobs.set_executor(InlineExecutor())  # the conversion finishes before `begin` returns

    tid = teachers.create(USERNAME, password)
    lid = lessons.create(tid, "Angles and loops")
    with tempfile.TemporaryDirectory() as tmp:
        deck = Path(tmp) / "deck.pptx"
        make_pptx.build(deck, [(f"Slide {i}", f"note {i}") for i in range(1, 11)])
        decks.begin(tid, lid, deck)
    handouts.import_docx(tid, lid, sample_handout(), "handout.docx")
    sha = files.put(INTERACTIVE_HTML, "text/html")
    lessons.replace_steps(tid, lid, [
        {"type": "slides", "title": "Intro", "settings": {"first": 1, "last": 5}},
        {"type": "interactive", "title": "Angles",
         "settings": {"file": sha, "name": "angles.html"}},
        {"type": "slides", "title": "Wrap-up", "settings": {"first": 6, "last": 10}},
    ])

    out = []
    for c in range(1, n_classes + 1):
        cid = classes.create(tid, f"Load {c}")
        students.add_many(cid, [roster.RosterLine(name=f"Student {c}-{i}")
                                for i in range(1, n_students + 1)])
        rid = runs.start(tid, lid, cid)
        out.append({"class_id": cid, "run_id": rid, "code": classes.get_owned(tid, cid)["code"]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--classes", type=int, default=3)
    ap.add_argument("--students", type=int, default=40)
    a = ap.parse_args()
    password = os.environ.get("TLP_SEED_PASSWORD", "")
    if not password:
        raise SystemExit("set TLP_SEED_PASSWORD")
    for r in seed(a.classes, a.students, password):
        print(f"class_id={r['class_id']} run_id={r['run_id']} code={r['code']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
