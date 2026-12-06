"""Students' answers to a handout's blanks: the rule two answers are compared by (`normalise`;
a re-upload merges answer lists with it too), saving what a student types, releasing the
answers for a run, and the handout as the student sees it.

Secrecy: before a run's answers are released, nothing here gives a student an accepted answer
or a right/wrong. `student_view` names every key it returns; it never passes on the teacher's
view minus a few fields. Saves never bump a revision; a release bumps `runs.rev` once.

Late writes: a save is accepted until `runs.GRACE_S` after the run ended and, separately,
until `runs.GRACE_S` after the answers were released. Releasing a run that ended long ago
opens no new window."""

import sqlite3
import unicodedata
from collections.abc import Sequence
from typing import Any

from app import db
from app.core.errors import Blocked
from app.services import members, runs

RELEASED = "Your teacher has released the answers"
NO_HANDOUT = "This lesson has no handout"
NOT_IN_HANDOUT = "That blank isn't in this lesson's handout"
MAX_VALUE_CHARS = 200

# An iPad's smart punctuation types curly quotes and primes where the answer has straight ones.
_QUOTES = str.maketrans(
    {**dict.fromkeys("‘’‚‛′", "'"), **dict.fromkeys("“”„‟″", '"')}
)

# Same tab: written only when its seq is higher. Another tab: the last to arrive wins.
_UPSERT = (
    "INSERT INTO blank_answers (run_id, student_id, blank_id, value, client, seq, updated_at)"
    " VALUES (?, ?, ?, ?, ?, ?, ?)"
    " ON CONFLICT (run_id, student_id, blank_id) DO UPDATE SET value = excluded.value,"
    " client = excluded.client, seq = excluded.seq, updated_at = excluded.updated_at"
    " WHERE blank_answers.client <> excluded.client OR excluded.seq > blank_answers.seq"
)


def normalise(value: str, match_case: bool) -> str:
    """`value` as it is compared: Unicode NFC; curly quotes and primes made straight; every
    Unicode space a space; stripped, with runs of whitespace collapsed to one space; and
    case-folded unless `match_case`."""
    text = unicodedata.normalize("NFC", value).translate(_QUOTES)
    text = " ".join(text.split())  # str.split() splits on every Unicode space
    return text if match_case else text.casefold()


def is_correct(value: str, accepted: Sequence[str], match_case: bool) -> bool:
    """Whether `value` matches one of the `accepted` answers under `normalise`. An empty value,
    or no accepted answers, is never correct."""
    given = normalise(value, match_case)
    return bool(given) and any(normalise(a, match_case) == given for a in accepted)


def _run_row(conn: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT lesson_id, status, ended_at, answers_released_at FROM runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"run {run_id} does not exist")
    return row


def save(
    run_id: int, student_id: int, client: str, items: list[tuple[int, str, int]]
) -> dict[str, list[int]]:
    """Save the student's answers, each item `(blank_id, value, seq)`, from the tab `client`.
    Returns `{"saved": [blank_id], "ignored": [blank_id]}`: an item is ignored when the stored
    answer came from the same tab with a `seq` at least as high. A value that is only spaces is
    stored as `''`; any other exactly as typed.

    `Blocked(runs.ENDED)` more than `GRACE_S` after the run ended, `Blocked(RELEASED)` more than
    `GRACE_S` after the answers were released. `ValueError` (and nothing written) for a value
    over 200 characters, a blank twice in one request, or a blank not in the lesson's handout.
    Records the student's activity, joining them to the run if needed; never bumps a revision."""
    seen: set[int] = set()
    for blank_id, value, _ in items:
        if len(value) > MAX_VALUE_CHARS:
            raise ValueError(f"An answer can be at most {MAX_VALUE_CHARS} characters")
        if blank_id in seen:
            raise ValueError("Send each blank at most once per save")
        seen.add(blank_id)
    saved: list[int] = []
    ignored: list[int] = []
    with db.transaction() as conn:
        run = _run_row(conn, run_id)
        now = db.now()
        if run["status"] != "live" and runs.past_grace(run["ended_at"], now):
            raise Blocked(runs.ENDED)
        released = run["answers_released_at"]
        if released is not None and runs.past_grace(released, now):
            raise Blocked(RELEASED)
        if not items:
            return {"saved": saved, "ignored": ignored}
        known = {
            r["id"]
            for r in conn.execute(
                "SELECT b.id FROM blanks b JOIN handouts h ON h.id = b.handout_id"
                " WHERE h.lesson_id = ?",
                (run["lesson_id"],),
            )
        }
        if not seen <= known:
            raise ValueError(NOT_IN_HANDOUT)
        for blank_id, value, seq in items:
            stored = value if value.strip() else ""
            cur = conn.execute(
                _UPSERT, (run_id, student_id, blank_id, stored, client, seq, now)
            )
            (saved if cur.rowcount else ignored).append(blank_id)
        members.join(conn, run_id, student_id)
        conn.execute(
            "UPDATE run_members SET last_activity_at = ? WHERE run_id = ? AND student_id = ?",
            (now, run_id, student_id),
        )
    return {"saved": saved, "ignored": ignored}


def release(run_id: int) -> None:
    """Release the run's answers: students see which are right, and their handout turns
    read-only. Only the first release sets the time and bumps `runs.rev`; it works on an ended
    run too. `LookupError` when the run does not exist."""
    with db.transaction() as conn:
        run = _run_row(conn, run_id)
        if run["answers_released_at"] is not None:
            return
        runs.bump(conn, run_id)
        conn.execute(
            "UPDATE runs SET answers_released_at = ? WHERE id = ?", (db.now(), run_id)
        )


def student_view(run_id: int, student_id: int) -> dict[str, Any]:
    """The handout as the student sees it in the run:
    `{version, sections: [{id, heading, slides, blocks}], blanks: [{id, code}],
    answers: {"<blank id>": value}, released, results?}`. Blanks are in the teacher's reading
    order. `results` (`{"<blank id>": {correct, accepted}}`, for every blank) is present only
    once the answers are released. `LookupError` when the run does not exist or its lesson has
    no handout."""
    # handouts imports this module at load time, so this one imports it at call time
    from app.services import handouts

    conn = db.connect()
    try:
        run = _run_row(conn, run_id)
        mine = {
            r["blank_id"]: r["value"]
            for r in conn.execute(
                "SELECT blank_id, value FROM blank_answers WHERE run_id = ? AND student_id = ?",
                (run_id, student_id),
            )
        }
    finally:
        conn.close()
    view = handouts.teacher_view(run["lesson_id"])
    if view is None:
        raise LookupError(NO_HANDOUT)
    released = run["answers_released_at"] is not None
    out: dict[str, Any] = {
        "version": view["version"],
        "sections": [
            {
                "id": s["id"],
                "heading": s["heading"],
                "slides": s["slides"],
                "blocks": s["blocks"],
            }
            for s in view["sections"]
        ],
        "blanks": [{"id": b["id"], "code": b["code"]} for b in view["blanks"]],
        "answers": {str(b["id"]): mine[b["id"]] for b in view["blanks"] if b["id"] in mine},
        "released": released,
    }
    if released:
        out["results"] = {
            str(b["id"]): {
                "correct": is_correct(mine.get(b["id"], ""), b["answers"], b["match_case"]),
                "accepted": list(b["answers"]),
            }
            for b in view["blanks"]
        }
    return out


def percent(part: int, whole: int) -> int:
    """`part` as a whole-number percentage of `whole`, halves rounded up; 0 when `whole` is 0."""
    return 0 if whole == 0 else (part * 200 + whole) // (whole * 2)


def teacher_detail(run_id: int) -> dict[str, Any]:
    """The teacher's view of a run's notes:
    `{released, blanks: [{id, number, section, answers, filled, correct, right_pct, top_wrong}]}`
    with the blanks in reading order. `filled` counts students with a non-empty answer;
    `top_wrong` is the commonest wrong value after `normalise` (ties broken alphabetically by
    that value), as `{value, names}`: its first-written raw form and the sorted names of the
    students who wrote it, or None when nothing wrong was written. The teacher may see the
    accepted answers. `LookupError` when the run does not exist or its lesson has no handout."""
    from app.services import handouts

    conn = db.connect()
    try:
        run = _run_row(conn, run_id)
        rows = conn.execute(
            "SELECT a.blank_id, a.value, a.updated_at, s.id AS sid, s.name FROM blank_answers a"
            " JOIN students s ON s.id = a.student_id WHERE a.run_id = ? AND a.value <> ''"
            " ORDER BY a.updated_at, s.id",
            (run_id,),
        ).fetchall()
    finally:
        conn.close()
    view = handouts.teacher_view(run["lesson_id"])
    if view is None:
        raise LookupError(NO_HANDOUT)
    headings = {s["id"]: s["heading"] for s in view["sections"]}
    by_blank: dict[int, list[Any]] = {}
    for r in rows:
        by_blank.setdefault(r["blank_id"], []).append(r)
    out = []
    for b in view["blanks"]:
        given = by_blank.get(b["id"], [])
        wrong: dict[str, list[Any]] = {}
        right = 0
        for r in given:
            if is_correct(r["value"], b["answers"], b["match_case"]):
                right += 1
            else:
                wrong.setdefault(normalise(r["value"], b["match_case"]), []).append(r)
        top = None
        if wrong:
            key = min(wrong, key=lambda k: (-len(wrong[k]), k))
            group = wrong[key]
            top = {
                "value": group[0]["value"],
                "names": sorted((g["name"] for g in group), key=lambda n: (n.casefold(), n)),
            }
        out.append({
            "id": b["id"],
            "number": b["number"],
            "section": headings.get(b["section_id"], ""),
            "answers": list(b["answers"]),
            "filled": len(given),
            "correct": right,
            "right_pct": percent(right, len(given)),
            "top_wrong": top,
        })
    return {"released": run["answers_released_at"] is not None, "blanks": out}
