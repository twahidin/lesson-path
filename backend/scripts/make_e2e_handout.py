"""Build `frontend/e2e/fixtures/handout.docx`: a small, deterministic teacher's copy for the
end-to-end journey. Two sections ("Counting loops", "Condition loops") with one highlighted
answer each, so two blanks: `for` and `while`.

    cd backend && .venv/bin/python scripts/make_e2e_handout.py

The result is committed; run this again only if the fixture should change.
"""

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "tests"))  # the test helpers: the .docx builder

from docx_fixtures import two_blanks  # noqa: E402

OUT = BACKEND.parent / "frontend" / "e2e" / "fixtures" / "handout.docx"

if __name__ == "__main__":
    OUT.write_bytes(two_blanks("for", "while"))
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
