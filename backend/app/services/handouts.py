"""A lesson's handout: the teacher's highlighted Word copy, read into sections of JSON blocks and
a list of blanks. A lesson has at most one.

Uploading reads the file and stores it and its pictures before the one write transaction. Inside
it, the new file replaces the old sections and blanks, carrying over the slide ticks and answers
wherever a section's heading and a blank's surrounding text still match (`_replace`); a first
upload is the same work against an empty handout. Nothing that holds students' work is ever
deleted: a re-upload that would lose an answered blank, or removing an answered handout, is
refused with its reason. While a run of the lesson is live, the handout cannot change.

A student's answer is work when its value is not empty. An emptied answer is no one's work, and
it goes with its blank: the key from `blank_answers` to `blanks` has no ON DELETE action, so the
emptied rows are deleted first, and a non-empty one still fails loudly."""

import json
import sqlite3
from collections import defaultdict, deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from app import db
from app.core.errors import Blocked
from app.services import answers, files, lessons
from app.services.docx_reader import ReadBlank, read_docx

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LIVE = "End the live lesson before changing its handout"
ANSWERED = "Students have answered this handout, so it can't be removed"
LOST = "Students have answered blanks this file no longer has: "
MAX_ANSWERS = 10
MAX_ANSWER_CHARS = 200
NAMED = 3  # at most this many blanks named in a refusal

# The answers that are a student's work (see the module docstring).
_WORK = "a.value <> ''"


# ---------------------------------------------------------------------------------------------
# Blocks


def _run_lists(block: dict) -> Iterator[list[dict]]:
    """A block's runs, or each of a table's cells' runs, in reading order."""
    if block["t"] == "table":
        for row in block["rows"]:
            yield from row
    elif "runs" in block:
        yield block["runs"]


def _blank_refs(blocks: list[dict]) -> Iterator[int]:
    """The blanks the blocks hold, in reading order."""
    for block in blocks:
        for runs in _run_lists(block):
            for run in runs:
                if "blank" in run:
                    yield run["blank"]


def _next_run_id(sections: list[tuple[str, list[dict]]]) -> int:
    """One more than the highest text-run id: the id a run split later takes."""
    ids = [
        run["id"]
        for _, blocks in sections
        for block in blocks
        for runs in _run_lists(block)
        for run in runs
        if "id" in run
    ]
    return max(ids, default=0) + 1


def _with_pictures(blocks: list[dict], urls: dict[str, str]) -> list[dict]:
    return [{**b, "src": urls[b["src"]]} if b["t"] == "img" else b for b in blocks]


def _with_blank_ids(blocks: list[dict], ids: dict[int, int]) -> list[dict]:
    """The reader's blank keys swapped for the stored blanks' ids."""

    def runs(rs: list[dict]) -> list[dict]:
        return [{"blank": ids[r["blank"]]} if "blank" in r else r for r in rs]

    out = []
    for block in blocks:
        if block["t"] == "table":
            out.append({**block, "rows": [[runs(cell) for cell in row] for row in block["rows"]]})
        elif "runs" in block:
            out.append({**block, "runs": runs(block["runs"])})
        else:
            out.append(block)
    return out


# ---------------------------------------------------------------------------------------------
# Answers and report lines


def _capped(number: int, found: Sequence[str], report: list[str]) -> list[str]:
    """At most 10 answers of at most 200 characters, each drop noted in the report."""
    kept = [a for a in found if len(a) <= MAX_ANSWER_CHARS]
    if len(kept) < len(found):
        report.append(f"Blank {number}'s answer is over 200 characters, so it was left out.")
    return _at_most_ten(number, kept, report)


def _at_most_ten(number: int, kept: list[str], report: list[str]) -> list[str]:
    if len(kept) > MAX_ANSWERS:
        line = f"Blank {number} had more than 10 answers; the first 10 were kept."
        if line not in report:
            report.append(line)
    return kept[:MAX_ANSWERS]


def _merged(
    number: int, new: list[str], old: list[str], match_case: bool, report: list[str]
) -> list[str]:
    """The file's answers, then the old ones not already among them, at most 10."""
    out = list(new)
    seen = {answers.normalise(a, match_case) for a in out}
    for answer in old:
        key = answers.normalise(answer, match_case)
        if key not in seen:
            seen.add(key)
            out.append(answer)
    return _at_most_ten(number, out, report)


def _near(blank: sqlite3.Row) -> str:
    """How a refusal or a report names an old blank: by the text around it, or by its first
    answer when it has none (a line of its own, say)."""
    before, after = blank["before_text"], blank["after_text"]
    if before or after:
        return f"“…{before} ___ {after}…”"
    found = json.loads(blank["answers_json"])
    return f"“{found[0]}”" if found else "“___”"


def _slides_note(heading: str) -> str:
    place = f"“{heading}”" if heading else "the text before the first heading"
    return f"Slide links for {place} could not be carried over"


# ---------------------------------------------------------------------------------------------
# Import and re-upload


def _owner_check(conn: sqlite3.Connection, teacher_id: int, lesson_id: int) -> None:
    if conn.execute(
        "SELECT 1 FROM lessons WHERE id = ? AND teacher_id = ?", (lesson_id, teacher_id)
    ).fetchone() is None:
        raise LookupError(f"lesson {lesson_id} not found")


def _refuse_while_live(conn: sqlite3.Connection, lesson_id: int) -> None:
    if conn.execute(
        "SELECT 1 FROM runs WHERE lesson_id = ? AND status = 'live'", (lesson_id,)
    ).fetchone():
        raise Blocked(LIVE)


def _answered(conn: sqlite3.Connection, handout_id: int) -> dict[int, int]:
    """Each answered blank's count of students' answers, across every run."""
    rows = conn.execute(
        "SELECT a.blank_id, COUNT(*) AS n FROM blank_answers a"
        f" JOIN blanks b ON b.id = a.blank_id WHERE b.handout_id = ? AND {_WORK}"
        " GROUP BY a.blank_id",
        (handout_id,),
    ).fetchall()
    return {r["blank_id"]: r["n"] for r in rows}


def import_docx(teacher_id: int, lesson_id: int, data: bytes, filename: str) -> dict[str, Any]:
    """Make `data` (a teacher's copy) the lesson's handout, or its new version; returns the
    teacher view. `LookupError` for a lesson that is not the teacher's, `DocxError` for a file
    that cannot be read, and `Blocked` during a live run or when students have answered a blank
    the new file no longer has (then nothing changes)."""
    lessons.get_owned(teacher_id, lesson_id)
    read = read_docx(data)
    # disk work, before and outside the transaction
    source_sha = files.put(data, DOCX_MIME)
    urls = {key: files.url(files.put(img.data, img.mime)) for key, img in read.images.items()}
    sections = [(s.heading, _with_pictures(s.blocks, urls)) for s in read.sections]
    next_run_id = _next_run_id(sections)
    now = db.now()
    with db.transaction() as conn:
        _owner_check(conn, teacher_id, lesson_id)  # it may have gone while the file was read
        _refuse_while_live(conn, lesson_id)
        row = conn.execute(
            "SELECT id, version FROM handouts WHERE lesson_id = ?", (lesson_id,)
        ).fetchone()
        if row is None:
            version = 1
            cur = conn.execute(
                "INSERT INTO handouts (lesson_id, source_sha, filename, version, next_run_id,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (lesson_id, source_sha, filename, version, next_run_id, now),
            )
            handout_id = int(cur.lastrowid)  # type: ignore[arg-type]
        else:
            handout_id, version = int(row["id"]), int(row["version"]) + 1
        notes = _replace(conn, handout_id, sections, read.blanks)
        conn.execute(
            "UPDATE handouts SET source_sha = ?, filename = ?, version = ?, next_run_id = ?,"
            " report_json = ?, updated_at = ? WHERE id = ?",
            (source_sha, filename, version, next_run_id, json.dumps(read.warnings + notes),
             now, handout_id),
        )
        conn.execute("UPDATE lessons SET updated_at = ? WHERE id = ?", (now, lesson_id))
    view = teacher_view(lesson_id)
    assert view is not None
    return view


@dataclass(frozen=True)
class _Planned:
    blank: ReadBlank
    section: int  # index of the new section it is in
    old_id: int | None  # the old blank it carries on, if any
    answers: list[str]


def _match_sections(old: list[str], new: list[str]) -> list[int | None]:
    """For each new heading, the index of the old section it carries on: the same case-folded
    heading, the k-th of a repeated heading matching the k-th."""
    queues: defaultdict[str, deque[int]] = defaultdict(deque)
    for i, heading in enumerate(old):
        queues[heading.casefold()].append(i)
    out: list[int | None] = []
    for heading in new:
        queue = queues[heading.casefold()]
        out.append(queue.popleft() if queue else None)
    return out


# The stages of matching a blank, in order: (exact, within the matching section). Each stage runs
# twice over every new blank still unmatched, in reading order, before the next one starts:
# first taking only old blanks that share an answer with it, then any (`_pick`).
_STAGES = ((True, True), (True, False), (False, True), (False, False))


def _pick(
    blank: ReadBlank,
    place: list[int],
    old: dict[int, sqlite3.Row],
    *,
    exact: bool,
    shared_only: bool,
) -> int | None:
    """The old blank in `place` that `blank` carries on, or None.

    Exact: the first with the same text before and after `blank`. Half: the only one with the
    same text before or the same text after. Old blanks that already accept one of `blank`'s
    answers (compared by `normalise`, with the old blank's match case) come first: an exact
    match takes the first of those, and a half match the only one, before falling back to all
    the candidates. With `shared_only` there is no falling back; without it, a blank with no
    text around it, new or old, matches nothing, since only a shared answer can tell such blanks
    apart."""

    def fits(row: sqlite3.Row) -> bool:
        same_before = row["before_text"] == blank.before
        same_after = row["after_text"] == blank.after
        return same_before and same_after if exact else same_before or same_after

    def shares(row: sqlite3.Row) -> bool:
        match_case = bool(row["match_case"])
        accepted = {answers.normalise(a, match_case) for a in json.loads(row["answers_json"])}
        return any(answers.normalise(a, match_case) in accepted for a in blank.answers)

    candidates = [o for o in place if fits(old[o])]
    if not shared_only:  # with no text around it, a blank, new or old, needs a shared answer
        if not (blank.before or blank.after):
            return None
        candidates = [o for o in candidates if old[o]["before_text"] or old[o]["after_text"]]
    sharing = [o for o in candidates if shares(old[o])]
    if shared_only:
        candidates = sharing
    if exact:
        return (sharing or candidates)[0] if candidates else None
    if len(sharing) == 1:
        return sharing[0]
    return candidates[0] if len(candidates) == 1 else None


def _replace(
    conn: sqlite3.Connection,
    handout_id: int,
    sections: list[tuple[str, list[dict]]],
    blanks: list[ReadBlank],
) -> list[str]:
    """Replace the handout's sections and blanks with the new file's, carrying over what
    matches. Returns the report's lines after the reader's warnings: answers dropped by the
    limits, then what could not be carried over. Raises `Blocked`, before any write, when an
    answered blank would be lost."""
    old_sections = conn.execute(
        "SELECT id, heading, blocks_json, slides_json FROM handout_sections"
        " WHERE handout_id = ? ORDER BY position",
        (handout_id,),
    ).fetchall()
    old = {
        r["id"]: r
        for r in conn.execute(
            "SELECT id, section_id, answers_json, match_case, before_text, after_text"
            " FROM blanks WHERE handout_id = ?",
            (handout_id,),
        )
    }
    answered = _answered(conn, handout_id)
    order = [b for s in old_sections for b in _blank_refs(json.loads(s["blocks_json"]))]
    unused = [b for b in order if b in old] + sorted(set(old) - set(order))

    # 1. sections, by heading
    carried = _match_sections([s["heading"] for s in old_sections], [h for h, _ in sections])

    # 2. blanks, in stages (`_STAGES`): exact matches before half matches, within the matching
    # section before anywhere, and a shared answer before none, so an earlier blank never takes
    # a later one's better pair
    where = {key: i for i, (_, blocks) in enumerate(sections) for key in _blank_refs(blocks)}
    matched: dict[int, int] = {}  # new blank key -> old blank id
    for exact, in_section in _STAGES:
        for shared_only in (True, False):
            for blank in blanks:
                if blank.key in matched:
                    continue
                place = unused
                if in_section:
                    match = carried[where[blank.key]]
                    if match is None:  # its section is new: it waits for the stage after
                        continue
                    section_id = old_sections[match]["id"]
                    place = [o for o in unused if old[o]["section_id"] == section_id]
                found = _pick(blank, place, old, exact=exact, shared_only=shared_only)
                if found is not None:
                    matched[blank.key] = found
                    unused.remove(found)

    report: list[str] = []
    planned: list[_Planned] = []
    for blank in blanks:
        final = _capped(blank.key, blank.answers, report)
        old_id = matched.get(blank.key)
        if old_id is not None:
            kept = old[old_id]
            final = _merged(
                blank.key, final, json.loads(kept["answers_json"]),
                bool(kept["match_case"]), report,
            )
        planned.append(_Planned(blank, where[blank.key], old_id, final))

    # 3. old blanks the new file no longer has
    lost = [o for o in unused if answered.get(o)]
    if lost:
        raise Blocked(LOST + ", ".join(_near(old[o]) for o in lost[:NAMED]))
    notes = [f"A blank near {_near(old[o])} could not be carried over" for o in unused]

    # 4. old sections the new file no longer has, if they had slide ticks
    used = set(carried)
    notes += [
        _slides_note(s["heading"])
        for i, s in enumerate(old_sections)
        if i not in used and json.loads(s["slides_json"])
    ]

    # 5. write: park the old sections, insert the new, re-point and add blanks, then delete
    conn.execute("UPDATE handout_sections SET position = -id WHERE handout_id = ?", (handout_id,))
    section_ids = []
    for position, ((heading, _), match) in enumerate(zip(sections, carried, strict=True)):
        cur = conn.execute(
            "INSERT INTO handout_sections (handout_id, position, heading, blocks_json,"
            " slides_json) VALUES (?, ?, ?, '[]', ?)",
            (handout_id, position, heading,
             old_sections[match]["slides_json"] if match is not None else "[]"),
        )
        section_ids.append(int(cur.lastrowid))  # type: ignore[arg-type]
    ids: dict[int, int] = {}
    for p in planned:
        values = (section_ids[p.section], json.dumps(p.answers), int(p.blank.code),
                  p.blank.before, p.blank.after)
        if p.old_id is None:
            cur = conn.execute(
                "INSERT INTO blanks (handout_id, section_id, answers_json, code, before_text,"
                " after_text) VALUES (?, ?, ?, ?, ?, ?)",
                (handout_id, *values),
            )
            ids[p.blank.key] = int(cur.lastrowid)  # type: ignore[arg-type]
        else:
            conn.execute(
                "UPDATE blanks SET section_id = ?, answers_json = ?, code = ?, before_text = ?,"
                " after_text = ? WHERE id = ?",
                (*values, p.old_id),
            )
            ids[p.blank.key] = p.old_id
    for section_id, (_, blocks) in zip(section_ids, sections, strict=True):
        conn.execute(
            "UPDATE handout_sections SET blocks_json = ? WHERE id = ?",
            (json.dumps(_with_blank_ids(blocks, ids)), section_id),
        )
    for o in unused:  # none is answered: an emptied answer goes with its blank
        conn.execute("DELETE FROM blank_answers WHERE blank_id = ? AND value = ''", (o,))
        conn.execute("DELETE FROM blanks WHERE id = ?", (o,))
    conn.execute(
        "DELETE FROM handout_sections WHERE handout_id = ? AND position < 0", (handout_id,)
    )
    return report + notes


# ---------------------------------------------------------------------------------------------
# Reading and removing


def teacher_view(lesson_id: int) -> dict[str, Any] | None:
    """The handout as the teacher reviews it, or None when the lesson has none:
    `{version, filename, report, sections: [{id, position, heading, slides, blocks}],
    blanks: [{id, section_id, number, answers, match_case, code, answered}]}`. Blanks are in
    reading order and `number` counts from 1; `answered` counts students' answers across
    every run."""
    conn = db.connect()
    try:
        conn.execute("BEGIN")  # one snapshot: a re-upload landing between reads cannot split it
        handout = conn.execute(
            "SELECT id, version, filename, report_json FROM handouts WHERE lesson_id = ?",
            (lesson_id,),
        ).fetchone()
        if handout is None:
            return None
        section_rows = conn.execute(
            "SELECT id, position, heading, blocks_json, slides_json FROM handout_sections"
            " WHERE handout_id = ? ORDER BY position",
            (handout["id"],),
        ).fetchall()
        blank_rows = {
            r["id"]: r
            for r in conn.execute(
                "SELECT id, section_id, answers_json, match_case, code FROM blanks"
                " WHERE handout_id = ?",
                (handout["id"],),
            )
        }
        answered = _answered(conn, handout["id"])
    finally:
        conn.close()
    sections = [
        {
            "id": r["id"],
            "position": r["position"],
            "heading": r["heading"],
            "slides": json.loads(r["slides_json"]),
            "blocks": json.loads(r["blocks_json"]),
        }
        for r in section_rows
    ]
    order = [b for s in sections for b in _blank_refs(s["blocks"]) if b in blank_rows]
    order += sorted(set(blank_rows) - set(order))
    return {
        "version": handout["version"],
        "filename": handout["filename"],
        "report": json.loads(handout["report_json"]),
        "sections": sections,
        "blanks": [
            {
                "id": bid,
                "section_id": blank_rows[bid]["section_id"],
                "number": number,
                "answers": json.loads(blank_rows[bid]["answers_json"]),
                "match_case": bool(blank_rows[bid]["match_case"]),
                "code": bool(blank_rows[bid]["code"]),
                "answered": answered.get(bid, 0),
            }
            for number, bid in enumerate(order, start=1)
        ],
    }


def summary(lesson_id: int) -> dict[str, int] | None:
    """`{version, sections, blanks}` (counts), or None when the lesson has no handout."""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT h.version,"
            " (SELECT COUNT(*) FROM handout_sections s WHERE s.handout_id = h.id) AS sections,"
            " (SELECT COUNT(*) FROM blanks b WHERE b.handout_id = h.id) AS blanks"
            " FROM handouts h WHERE h.lesson_id = ?",
            (lesson_id,),
        ).fetchone()
    finally:
        conn.close()
    return None if row is None else dict(row)


def remove(teacher_id: int, lesson_id: int) -> None:
    """Remove the lesson's handout (nothing happens when it has none). `LookupError` for a
    lesson that is not the teacher's; `Blocked` during a live run or once students have
    answered it. Stored files stay: they are content-addressed and may be shared."""
    with db.transaction() as conn:
        _owner_check(conn, teacher_id, lesson_id)
        row = conn.execute("SELECT id FROM handouts WHERE lesson_id = ?", (lesson_id,)).fetchone()
        if row is None:
            return
        _refuse_while_live(conn, lesson_id)
        if _answered(conn, row["id"]):
            raise Blocked(ANSWERED)
        conn.execute(
            "DELETE FROM blank_answers WHERE value = '' AND blank_id IN"
            " (SELECT id FROM blanks WHERE handout_id = ?)",
            (row["id"],),
        )
        conn.execute("DELETE FROM handouts WHERE id = ?", (row["id"],))
        conn.execute("UPDATE lessons SET updated_at = ? WHERE id = ?", (db.now(), lesson_id))
