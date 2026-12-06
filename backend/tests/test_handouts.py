"""A lesson's handout: importing a teacher's copy, and re-uploading it without losing the slide
ticks, the answers the teacher entered, or the students' work."""

import hashlib
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app import db
from app.core.errors import Blocked
from app.services import files, handouts, lessons, runs, students, teachers
from app.services.docx_reader import DocxError, read_docx
from docx_fixtures import EMF_BYTES, DocxBuilder, hl, png_bytes, sample_handout

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LIVE = "End the live lesson before changing its handout"


@pytest.fixture
def lesson():
    tid = teachers.create("t1", "pw")
    return SimpleNamespace(tid=tid, lid=lessons.create(tid, "Loops"))


@pytest.fixture
def ended(world):
    """The world's lesson with its run ended (a handout can change), and a student in its class."""
    runs.end(world.rid)
    world.sid = students.add(world.cid, "Aisha")
    return world


def _doc(*sections) -> bytes:
    """A .docx of `(heading, [paragraph parts, ...])` sections; a heading of None adds none."""
    doc = DocxBuilder()
    for heading, paragraphs in sections:
        if heading is not None:
            doc.heading(heading)
        for parts in paragraphs:
            doc.paragraph(*parts)
    return doc.to_bytes()


def _answer(run_id, student_id, blank_id, value):
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO blank_answers (run_id, student_id, blank_id, value, client, seq,"
            " updated_at) VALUES (?, ?, ?, ?, 'tab-1', 1, ?)",
            (run_id, student_id, blank_id, value, db.now()),
        )


def _sql(sql, *args):
    with db.transaction() as conn:
        conn.execute(sql, args)


def _blank(view, answer):
    (found,) = [b for b in view["blanks"] if answer in b["answers"]]
    return found


def _section(view, heading):
    (found,) = [s for s in view["sections"] if s["heading"] == heading]
    return found


def _count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ---------------------------------------------------------------------------------------------
# Import


def test_import_stores_sections_blanks_and_pictures(lesson, conn):
    view = handouts.import_docx(lesson.tid, lesson.lid, sample_handout(), "loops.docx")
    assert (view["version"], view["filename"], view["report"]) == (1, "loops.docx", [])
    sections = view["sections"]
    assert [s["heading"] for s in sections] == [
        "Loops in Python", "Counting loops", "Condition loops"
    ]
    assert [s["position"] for s in sections] == [0, 1, 2]
    assert all(s["slides"] == [] for s in sections)

    blanks = view["blanks"]
    assert [b["number"] for b in blanks] == [1, 2, 3, 4, 5, 6]
    assert [b["answers"] for b in blanks] == [
        ["for"], ["iteration", "pass"], ["print"], ["0, 1 and 2"], ["while"], ["how many times"]
    ]
    assert [b["code"] for b in blanks] == [False, False, True, False, False, False]
    assert all(b["match_case"] is False and b["answered"] == 0 for b in blanks)
    assert [b["section_id"] for b in blanks] == [sections[1]["id"]] * 4 + [sections[2]["id"]] * 2

    # blocks point at the stored blanks, and never carry an answer
    assert sections[1]["blocks"][0]["runs"][1] == {"blank": blanks[0]["id"]}
    table = sections[2]["blocks"][-2]
    assert table["t"] == "table" and {"blank": blanks[5]["id"]} in table["rows"][1][1]
    assert "iteration" not in json.dumps(sections) and "how many" not in json.dumps(sections)

    # the picture is stored and its block points at it
    sha = hashlib.sha256(png_bytes()).hexdigest()
    assert sections[2]["blocks"][-1] == {
        "t": "img", "src": f"/api/files/{sha}", "alt": "A flowchart of a loop"
    }
    assert files.mime_of(sha) == "image/png" and files.path_of(sha).is_file()

    # the teacher's copy is kept as a Word file; text-run ids go on after the table's last (19)
    row = conn.execute("SELECT source_sha, next_run_id FROM handouts").fetchone()
    assert files.mime_of(row["source_sha"]) == DOCX_MIME
    assert row["next_run_id"] == 20


def test_the_teachers_copy_is_stored_byte_for_byte(lesson, conn):
    data = sample_handout()
    handouts.import_docx(lesson.tid, lesson.lid, data, "loops.docx")
    sha = conn.execute("SELECT source_sha FROM handouts").fetchone()[0]
    assert sha == hashlib.sha256(data).hexdigest()
    assert files.path_of(sha).read_bytes() == data


def test_import_is_refused_during_a_live_run(world):
    with pytest.raises(Blocked, match=LIVE):
        handouts.import_docx(world.tid, world.lid, sample_handout(), "loops.docx")
    assert handouts.teacher_view(world.lid) is None
    runs.end(world.rid)
    handouts.import_docx(world.tid, world.lid, sample_handout(), "loops.docx")
    runs.reopen(world.rid)
    other = _doc(("Loops", [["A ", hl("for"), " loop."]]))
    with pytest.raises(Blocked, match=LIVE):
        handouts.import_docx(world.tid, world.lid, other, "v2.docx")
    view = handouts.teacher_view(world.lid)
    assert (view["version"], view["filename"], len(view["blanks"])) == (1, "loops.docx", 6)


def test_import_for_another_teachers_lesson_is_a_lookup_error(lesson):
    other = teachers.create("t2", "pw")
    with pytest.raises(LookupError):
        handouts.import_docx(other, lesson.lid, sample_handout(), "loops.docx")
    assert handouts.teacher_view(lesson.lid) is None


def test_an_unreadable_file_raises_its_message_and_stores_nothing(lesson, conn):
    with pytest.raises(DocxError):
        handouts.import_docx(lesson.tid, lesson.lid, b"not a word file", "x.docx")
    assert handouts.teacher_view(lesson.lid) is None
    assert _count(conn, "files") == 0


def test_the_readers_warnings_are_the_report(lesson):
    doc = DocxBuilder()
    doc.heading("Pictures")
    doc.paragraph("A ", hl("loop"), " repeats.")
    doc.picture(EMF_BYTES, content_type="image/x-emf", ext="emf")
    data = doc.to_bytes()
    warnings = read_docx(data).warnings
    assert warnings  # the EMF picture
    assert handouts.import_docx(lesson.tid, lesson.lid, data, "p.docx")["report"] == warnings


def test_import_caps_answers_at_ten_of_200_characters(lesson):
    data = _doc(("Caps", [
        ["Pick ", hl(" / ".join(f"a{i}" for i in range(12))), " now."],
        ["Long ", hl("x" * 201), " text."],
        ["Mixed ", hl("ok / " + "y" * 201), " end."],
        ["Edge ", hl("z" * 200), " fits."],
    ]))
    view = handouts.import_docx(lesson.tid, lesson.lid, data, "caps.docx")
    assert [b["answers"] for b in view["blanks"]] == [
        [f"a{i}" for i in range(10)], [], ["ok"], ["z" * 200]
    ]
    assert view["report"] == [
        "Blank 1 had more than 10 answers; the first 10 were kept.",
        "Blank 2's answer is over 200 characters, so it was left out.",
        "Blank 3's answer is over 200 characters, so it was left out.",
    ]


def test_summary_counts_sections_and_blanks(lesson):
    assert handouts.summary(lesson.lid) is None
    handouts.import_docx(lesson.tid, lesson.lid, sample_handout(), "loops.docx")
    assert handouts.summary(lesson.lid) == {"version": 1, "sections": 3, "blanks": 6}


def test_answered_counts_non_empty_answers_across_runs(ended, conn):
    view = handouts.import_docx(ended.tid, ended.lid, sample_handout(), "loops.docx")
    first, second = view["blanks"][0]["id"], view["blanks"][1]["id"]
    ben = students.add(ended.cid, "Ben")
    later = runs.start(ended.tid, ended.lid, ended.cid)
    runs.end(later)
    _answer(ended.rid, ended.sid, first, "for")
    _answer(later, ended.sid, first, "four")
    _answer(ended.rid, ben, first, "")
    _answer(ended.rid, ben, second, "")
    answered = {b["id"]: b["answered"] for b in handouts.teacher_view(ended.lid)["blanks"]}
    assert (answered[first], answered[second]) == (2, 0)


# ---------------------------------------------------------------------------------------------
# Re-upload

FOR = ["A ", hl("for"), " loop repeats a block a fixed number of times."]
ITERATION = ["Each pass through the loop is called an ", hl("iteration"), "."]
WHILE = ["A ", hl("while"), " loop repeats as long as its condition is true."]
V1 = (("Counting loops", [FOR, ITERATION]), ("Condition loops", [WHILE]))
WITHOUT_ITERATION = (("Counting loops", [FOR]), ("Condition loops", [WHILE]))


def test_reupload_keeps_slide_ticks_and_answers_where_text_matches(ended, conn):
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(*V1), "v1.docx")
    old_for, old_iter, old_while = (_blank(v1, a)["id"] for a in ("for", "iteration", "while"))
    counting = _section(v1, "Counting loops")["id"]
    _sql("UPDATE handout_sections SET slides_json = '[1, 2]' WHERE id = ?", counting)
    _sql("UPDATE blanks SET answers_json = '[\"for\", \"counted\"]' WHERE id = ?", old_for)
    _sql("UPDATE blanks SET match_case = 1 WHERE id = ?", old_while)
    _answer(ended.rid, ended.sid, old_for, "for")

    v2 = _doc(
        ("Introduction", [["Read this first."]]),
        ("COUNTING LOOPS", [["A ", hl("For"), " loop repeats a block a fixed number of times."]]),
        ("Condition loops", [
            ["A ", hl("While"), " loop repeats as long as its condition is true."],
            ITERATION,
        ]),
    )
    view = handouts.import_docx(ended.tid, ended.lid, v2, "v2.docx")
    assert (view["version"], view["filename"], view["report"]) == (2, "v2.docx", [])
    assert [(s["heading"], s["slides"]) for s in view["sections"]] == [
        ("Introduction", []), ("COUNTING LOOPS", [1, 2]), ("Condition loops", [])
    ]
    blanks = view["blanks"]
    # reading order, not id order: the iteration paragraph moved below the while one
    assert [b["id"] for b in blanks] == [old_for, old_while, old_iter]
    assert [b["number"] for b in blanks] == [1, 2, 3]
    # the file's answer first, then the alternative the teacher added ("for" is "For")
    assert blanks[0]["answers"] == ["For", "counted"]
    assert blanks[0]["answered"] == 1
    assert conn.execute(
        "SELECT value FROM blank_answers WHERE blank_id = ?", (old_for,)
    ).fetchone()[0] == "for"
    # match case is kept, and the old answer is compared with it ("while" is not "While")
    assert (blanks[1]["match_case"], blanks[1]["answers"]) == (True, ["While", "while"])
    # a blank that moved to another section follows it
    assert blanks[2]["section_id"] == _section(view, "Condition loops")["id"]
    assert blanks[0]["section_id"] == _section(view, "COUNTING LOOPS")["id"]
    assert _count(conn, "blanks") == 3 and _count(conn, "handout_sections") == 3
    assert conn.execute("SELECT MIN(position) FROM handout_sections").fetchone()[0] == 0


def test_reupload_moves_code_and_context_to_the_new_values(lesson, conn):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Output", [
        ["A ", hl("for"), " loop repeats a block a fixed number of times."],
        ["Call ", hl("print"), " to show a value."],
    ])), "v1.docx")
    old_for, old_print = _blank(v1, "for")["id"], _blank(v1, "print")["id"]
    assert _blank(v1, "print")["code"] is False
    v2 = _doc(("Output", [
        ["A ", hl("for"), " loop runs a block a fixed number of times."],  # `after` changed
        ["Call ", hl("print", font="Consolas"), " to show a value."],  # now code
    ]))
    view = handouts.import_docx(lesson.tid, lesson.lid, v2, "v2.docx")
    assert _blank(view, "for")["id"] == old_for  # matched on `before` alone
    row = conn.execute(
        "SELECT before_text, after_text FROM blanks WHERE id = ?", (old_for,)
    ).fetchone()
    assert tuple(row) == ("a", "loop runs a block a fixed number of time")  # 40 characters
    assert (_blank(view, "print")["id"], _blank(view, "print")["code"]) == (old_print, True)


def test_reupload_prefers_a_blank_in_the_matching_section(lesson):
    """Both blanks read "a ___ loop repeats."; the sections swap places in the new file."""
    def doc(*headings):
        return _doc(*((h, [["A ", hl(h.lower()), " loop repeats."]]) for h in headings))

    def ids(view):
        return {s["heading"]: b["id"] for s in view["sections"] for b in view["blanks"]
                if b["section_id"] == s["id"]}

    v1 = handouts.import_docx(lesson.tid, lesson.lid, doc("For", "While"), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, doc("While", "For"), "v2.docx")
    assert ids(view) == ids(v1)


def test_a_half_match_must_be_the_only_one(lesson):
    """Two old blanks follow "a"; a new one after "a" with new text after it matches neither."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Loops", [
        ["A ", hl("for"), " loop repeats."],
        ["A ", hl("while"), " loop stops."],
    ])), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Loops", [
        ["A ", hl("until"), " loop waits."],
    ])), "v2.docx")
    assert [b["answers"] for b in view["blanks"]] == [["until"]]
    assert view["blanks"][0]["id"] not in {b["id"] for b in v1["blanks"]}
    assert view["report"] == [
        "A blank near “…a ___ loop repeats.…” could not be carried over",
        "A blank near “…a ___ loop stops.…” could not be carried over",
    ]


def test_an_exact_match_wins_over_an_earlier_half_match(ended, conn):
    """A new "while" paragraph comes first and half-matches the old "for" blank (both after
    "a"); the "for" paragraph after it matches exactly, and keeps the students' answers."""
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(("Loops", [
        ["A ", hl("for"), " loop repeats."],
    ])), "v1.docx")
    old_for = _blank(v1, "for")["id"]
    _answer(ended.rid, ended.sid, old_for, "for")
    view = handouts.import_docx(ended.tid, ended.lid, _doc(("Loops", [
        ["A ", hl("while"), " loop stops."],
        ["A ", hl("for"), " loop repeats."],
    ])), "v2.docx")
    new_while, kept_for = view["blanks"]
    assert (kept_for["id"], kept_for["answers"], kept_for["answered"]) == (old_for, ["for"], 1)
    assert new_while["id"] != old_for and new_while["answers"] == ["while"]
    assert view["report"] == []


ALONE = [[hl("alpha")], [hl("bravo")], [hl("charlie")]]  # no text around: no context at all


def test_blanks_with_no_context_are_told_apart_by_their_answers(ended, conn):
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(("Words", ALONE)), "v1.docx")
    _answer(ended.rid, ended.sid, _blank(v1, "alpha")["id"], "alpha")
    _answer(ended.rid, ended.sid, _blank(v1, "bravo")["id"], "bravo")
    with pytest.raises(Blocked) as e:  # bravo is gone, and it was answered
        handouts.import_docx(ended.tid, ended.lid, _doc(("Words", [ALONE[0], ALONE[2]])), "v2.docx")
    assert e.value.reason == (
        "Students have answered blanks this file no longer has: “bravo”"
    )
    assert handouts.teacher_view(ended.lid) == {**v1, "blanks": [
        {**b, "answered": int(b["answers"] != ["charlie"])} for b in v1["blanks"]
    ]}


def test_an_unanswered_blank_with_no_context_drops_out_by_its_answer(lesson):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Words", ALONE)), "v1.docx")
    v2 = _doc(("Words", [ALONE[0], ALONE[2]]))
    view = handouts.import_docx(lesson.tid, lesson.lid, v2, "v2.docx")
    assert [(b["id"], b["answers"]) for b in view["blanks"]] == [
        (_blank(v1, "alpha")["id"], ["alpha"]), (_blank(v1, "charlie")["id"], ["charlie"])
    ]
    assert view["report"] == ["A blank near “bravo” could not be carried over"]


def test_a_renamed_section_does_not_swap_answers(ended):
    """Both blanks read "a ___ loop repeats."; "While" is renamed and moved first, so its
    section matches nothing, and must not take the "For" section's exact pair."""
    def para(word):
        return ["A ", hl(word), " loop repeats."]

    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(
        ("For", [para("for")]), ("While", [para("while")])), "v1.docx")
    old = {w: _blank(v1, w)["id"] for w in ("for", "while")}
    for word, bid in old.items():
        _answer(ended.rid, ended.sid, bid, word)
    view = handouts.import_docx(ended.tid, ended.lid, _doc(
        ("While loops", [para("while")]), ("For", [para("for")])), "v2.docx")
    assert [(b["id"], b["answers"], b["answered"]) for b in view["blanks"]] == [
        (old["while"], ["while"], 1), (old["for"], ["for"], 1)
    ]
    assert view["report"] == []


def test_a_student_copy_keeps_each_answer_in_its_section(ended):
    """The new file has "_____" lines (no answers to compare) and its sections swapped: the
    section decides."""
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(
        ("For", [["A ", hl("for"), " loop repeats."]]),
        ("While", [["A ", hl("while"), " loop repeats."]]),
    ), "v1.docx")
    old = {w: _blank(v1, w)["id"] for w in ("for", "while")}
    for word, bid in old.items():
        _answer(ended.rid, ended.sid, bid, word)
    view = handouts.import_docx(ended.tid, ended.lid, _doc(
        ("While", [["A ", "_____", " loop repeats."]]),
        ("For", [["A ", "_____", " loop repeats."]]),
    ), "v2.docx")
    assert [(b["id"], b["answers"]) for b in view["blanks"]] == [
        (old["while"], ["while"]), (old["for"], ["for"])
    ]


def test_answers_are_compared_with_the_old_blanks_match_case(lesson):
    """Two blanks with no context: the first accepts "for" with match case on, the second
    "FOR" with it off. A new "For" is the second's answer, not the first's."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("Words", [[hl("first")], [hl("second")]])), "v1.docx")
    first, second = _blank(v1, "first")["id"], _blank(v1, "second")["id"]
    _sql("UPDATE blanks SET answers_json = '[\"for\"]', match_case = 1 WHERE id = ?", first)
    _sql("UPDATE blanks SET answers_json = '[\"FOR\"]', match_case = 0 WHERE id = ?", second)
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("Words", [[hl("For")]])), "v2.docx")
    assert [(b["id"], b["answers"]) for b in view["blanks"]] == [(second, ["For"])]
    assert view["report"] == ["A blank near “for” could not be carried over"]


def _words(*words):
    """A section of answers each on a line of its own: blanks with no text around them."""
    return _doc(("Words", [[hl(w)] for w in words]))


def test_a_blank_with_no_context_carries_over_only_by_a_shared_answer(lesson):
    """`w` is deleted and `z` put in before `y`: `z` shares no answer, so it is new."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _words("y", "w"), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, _words("z", "y"), "v2.docx")
    new_z, kept_y = view["blanks"]
    assert (kept_y["id"], kept_y["answers"]) == (_blank(v1, "y")["id"], ["y"])
    assert new_z["id"] not in {b["id"] for b in v1["blanks"]} and new_z["answers"] == ["z"]
    assert view["report"] == ["A blank near “w” could not be carried over"]


def test_an_answered_blank_with_no_context_is_not_handed_to_another(ended):
    v1 = handouts.import_docx(ended.tid, ended.lid, _words("y", "w"), "v1.docx")
    for word in ("y", "w"):
        _answer(ended.rid, ended.sid, _blank(v1, word)["id"], word)
    with pytest.raises(Blocked) as e:
        handouts.import_docx(ended.tid, ended.lid, _words("z", "y"), "v2.docx")
    assert e.value.reason == "Students have answered blanks this file no longer has: “w”"
    assert handouts.teacher_view(ended.lid)["version"] == 1


def test_a_blank_with_text_on_one_side_still_carries_without_a_shared_answer(lesson):
    """The text before it and its answer were both retyped; nothing comes after it, as before."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Range", [
        ["Range(3) give ", hl("0 1 2")],
        ["A ", hl("for"), " loop repeats."],
    ])), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Range", [
        ["Range(3) gives ", hl("0, 1 and 2")],
        ["A ", hl("for"), " loop repeats."],
    ])), "v2.docx")
    assert view["blanks"][0]["id"] == _blank(v1, "0 1 2")["id"]
    assert view["blanks"][0]["answers"] == ["0, 1 and 2", "0 1 2"]
    assert view["report"] == []


NAMED_CHARLIE = (("Words", [["Name ", hl("charlie")]]),)  # nothing after it, like a lone blank


def test_an_old_blank_with_no_context_is_not_taken_by_its_empty_side(ended):
    v1 = handouts.import_docx(ended.tid, ended.lid, _words("bravo"), "v1.docx")
    _answer(ended.rid, ended.sid, _blank(v1, "bravo")["id"], "bravo")
    with pytest.raises(Blocked) as e:
        handouts.import_docx(ended.tid, ended.lid, _doc(*NAMED_CHARLIE), "v2.docx")
    assert e.value.reason == "Students have answered blanks this file no longer has: “bravo”"
    assert handouts.teacher_view(ended.lid)["version"] == 1


def test_an_unanswered_old_blank_with_no_context_drops_out(lesson):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _words("bravo"), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(*NAMED_CHARLIE), "v2.docx")
    (charlie,) = view["blanks"]
    assert charlie["id"] != _blank(v1, "bravo")["id"] and charlie["answers"] == ["charlie"]
    assert view["report"] == ["A blank near “bravo” could not be carried over"]


def test_a_blank_with_no_context_and_no_answer_is_named_by_a_line(lesson):
    handouts.import_docx(lesson.tid, lesson.lid, _doc(("Words", [["_____"]])), "v1.docx")
    v2 = _doc(("Words", [["A ", hl("for"), " loop."]]))
    view = handouts.import_docx(lesson.tid, lesson.lid, v2, "v2.docx")
    assert view["report"] == ["A blank near “___” could not be carried over"]


def test_shared_answers_are_paired_before_the_rest_in_an_exact_stage(lesson):
    """Every blank reads "a ___ loop."; `until` comes first and shares nothing, so it must not
    take old `for` before the new `for` gets its turn."""
    def doc(*words):
        return _doc(("Loops", [["A ", hl(w), " loop."] for w in words]))

    v1 = handouts.import_docx(lesson.tid, lesson.lid, doc("for", "while"), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, doc("until", "for"), "v2.docx")
    until, kept_for = view["blanks"]
    assert (kept_for["id"], kept_for["answers"]) == (_blank(v1, "for")["id"], ["for"])
    assert (until["id"], until["answers"]) == (_blank(v1, "while")["id"], ["until", "while"])


def test_shared_answers_are_paired_before_the_rest_in_a_half_stage(lesson):
    """New `r` half-matches only old `p` (by the text after it) and shares nothing; new `p`
    half-matches old `p` and old `q` (by the text before it) and shares `p`: it takes old `p`."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Words", [
        ["Old ", hl("p"), " ends here."],
        ["Old ", hl("q"), " stops now."],
    ])), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Words", [
        ["New ", hl("r"), " ends here."],
        ["Old ", hl("p"), " goes on."],
    ])), "v2.docx")
    new_r, kept_p = view["blanks"]
    assert (kept_p["id"], kept_p["answers"]) == (_blank(v1, "p")["id"], ["p"])
    assert new_r["id"] not in {b["id"] for b in v1["blanks"]} and new_r["answers"] == ["r"]
    assert view["report"] == [
        "A blank near “…old ___ stops now.…” could not be carried over"
    ]


def test_a_shared_answer_settles_a_half_match(lesson):
    """Two old blanks follow "a"; the new one also follows "a" and keeps the answer "for"."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Loops", [
        ["A ", hl("for"), " loop repeats."],
        ["A ", hl("while"), " loop stops."],
    ])), "v1.docx")
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(("Loops", [
        ["A ", hl("for"), " loop waits."],
    ])), "v2.docx")
    assert [(b["id"], b["answers"]) for b in view["blanks"]] == [(_blank(v1, "for")["id"], ["for"])]
    assert view["report"] == [
        "A blank near “…a ___ loop stops.…” could not be carried over"
    ]


def test_half_matches_in_matched_sections_come_first(lesson):
    """The renamed "While loops" comes first, and its blank's only half match is the "For"
    section's; the "For" section's own blank half-matches it too, and takes it."""
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("For", [["A ", hl("for"), " loop repeats."]]),
        ("While", [["The ", hl("while"), " loop stops."]]),
    ), "v1.docx")
    old_for = _blank(v1, "for")["id"]
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("While loops", [["A ", hl("while"), " loop runs."]]),
        ("For", [["A ", hl("for"), " loop goes."]]),
    ), "v2.docx")
    new_while, kept_for = view["blanks"]
    assert (kept_for["id"], kept_for["answers"]) == (old_for, ["for"])
    assert new_while["id"] not in {b["id"] for b in v1["blanks"]}
    assert new_while["answers"] == ["while"]
    assert view["report"] == [
        "A blank near “…the ___ loop stops.…” could not be carried over"
    ]


def test_reupload_reports_what_it_could_not_carry(lesson, conn):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("Counting loops", [["A ", hl("for"), " loop repeats a block."]]),
        ("Old section", [["This ", hl("goes"), " away."]]),
        ("Plain section", [["No blanks here."]]),
    ), "v1.docx")
    _sql("UPDATE handout_sections SET slides_json = '[3]' WHERE id = ?",
         _section(v1, "Old section")["id"])
    doc = DocxBuilder()
    doc.heading("Counting loops")
    doc.paragraph("A ", hl("for"), " loop repeats a block.")
    doc.heading("New section")
    doc.paragraph("Something ", hl("else"), " here.")
    doc.picture(EMF_BYTES, content_type="image/x-emf", ext="emf")
    data = doc.to_bytes()
    warnings = read_docx(data).warnings
    assert warnings
    view = handouts.import_docx(lesson.tid, lesson.lid, data, "v2.docx")
    assert view["report"] == warnings + [
        "A blank near “…this ___ away.…” could not be carried over",
        "Slide links for “Old section” could not be carried over",
    ]
    assert [b["answers"] for b in view["blanks"]] == [["for"], ["else"]]
    assert _count(conn, "blanks") == 2


def test_slide_links_before_the_first_heading_are_named_so(lesson):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        (None, [["Intro text."]]), ("Loops", [["A ", hl("for"), " loop."]])), "v1.docx")
    _sql("UPDATE handout_sections SET slides_json = '[1]' WHERE id = ?", _section(v1, "")["id"])
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("Loops", [["A ", hl("for"), " loop."]])), "v2.docx")
    assert view["report"] == [
        "Slide links for the text before the first heading could not be carried over"
    ]


def test_reupload_refuses_to_drop_an_answered_blank(ended, conn):
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(*V1), "v1.docx")
    _answer(ended.rid, ended.sid, _blank(v1, "iteration")["id"], "iter")
    with pytest.raises(Blocked) as e:
        handouts.import_docx(ended.tid, ended.lid, _doc(*WITHOUT_ITERATION), "v2.docx")
    assert e.value.reason == (
        "Students have answered blanks this file no longer has: "
        "“…each pass through the loop is called an ___ .…”"
    )
    # nothing changed: the same version, sections and blanks (one now answered)
    assert handouts.teacher_view(ended.lid) == {**v1, "blanks": [
        {**b, "answered": int(b["answers"] == ["iteration"])} for b in v1["blanks"]
    ]}
    assert _count(conn, "blank_answers") == 1 and _count(conn, "handout_sections") == 2


def test_the_refusal_names_at_most_three_blanks(ended):
    words = ["alpha", "bravo", "charlie", "delta"]
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(
        ("Words", [[f"Word {w} is ", hl(w), f" for {w}."] for w in words])), "v1.docx")
    for w in words:
        _answer(ended.rid, ended.sid, _blank(v1, w)["id"], w)
    with pytest.raises(Blocked) as e:
        handouts.import_docx(ended.tid, ended.lid, _doc(("Words", [["Nothing."]])), "v2.docx")
    assert e.value.reason == (
        "Students have answered blanks this file no longer has: "
        "“…word alpha is ___ for alpha.…”, “…word bravo is ___ for bravo.…”, "
        "“…word charlie is ___ for charlie.…”"
    )


def test_an_empty_answer_does_not_hold_a_blank(ended, conn):
    v1 = handouts.import_docx(ended.tid, ended.lid, _doc(*V1), "v1.docx")
    _answer(ended.rid, ended.sid, _blank(v1, "iteration")["id"], "")
    view = handouts.import_docx(ended.tid, ended.lid, _doc(*WITHOUT_ITERATION), "v2.docx")
    assert view["version"] == 2 and len(view["blanks"]) == 2
    assert _count(conn, "blank_answers") == 0


def test_reupload_matches_repeated_headings_in_order(lesson):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("Practice", [["First ", hl("one"), " here."]]),
        ("Practice", [["Second ", hl("two"), " here."]]),
    ), "v1.docx")
    first, second = (s["id"] for s in v1["sections"])
    _sql("UPDATE handout_sections SET slides_json = '[1]' WHERE id = ?", first)
    _sql("UPDATE handout_sections SET slides_json = '[2]' WHERE id = ?", second)
    view = handouts.import_docx(lesson.tid, lesson.lid, _doc(
        ("Practice", [["First ", hl("one"), " changed."]]),
        ("practice", [["Second ", hl("two"), " changed."]]),
        ("Practice", [["Third."]]),
    ), "v2.docx")
    assert [(s["heading"], s["slides"]) for s in view["sections"]] == [
        ("Practice", [1]), ("practice", [2]), ("Practice", [])
    ]
    assert view["report"] == []


def test_reupload_merge_is_capped_at_ten(lesson):
    v1 = handouts.import_docx(lesson.tid, lesson.lid, _doc(*V1), "v1.docx")
    old = [f"old{i}" for i in range(10)]
    _sql("UPDATE blanks SET answers_json = ? WHERE id = ?", json.dumps(old),
         _blank(v1, "for")["id"])
    new = ["A ", hl("new"), " loop repeats a block a fixed number of times."]
    v2 = _doc(("Counting loops", [new, ITERATION]), ("Condition loops", [WHILE]))
    view = handouts.import_docx(lesson.tid, lesson.lid, v2, "v2.docx")
    assert view["blanks"][0]["answers"] == ["new"] + old[:9]
    assert view["report"] == ["Blank 1 had more than 10 answers; the first 10 were kept."]


def test_reupload_sets_the_next_run_id_from_the_new_file(lesson, conn):
    handouts.import_docx(lesson.tid, lesson.lid, sample_handout(), "loops.docx")
    v2 = _doc(("Loops", [["A ", hl("for"), " loop."]]))
    handouts.import_docx(lesson.tid, lesson.lid, v2, "v2.docx")
    assert conn.execute("SELECT next_run_id FROM handouts").fetchone()[0] == 3


# ---------------------------------------------------------------------------------------------
# Removing


def test_removing_an_answered_handout_is_refused(ended, conn):
    v1 = handouts.import_docx(ended.tid, ended.lid, sample_handout(), "loops.docx")
    _answer(ended.rid, ended.sid, v1["blanks"][0]["id"], "for")
    with pytest.raises(Blocked, match="Students have answered this handout"):
        handouts.remove(ended.tid, ended.lid)
    assert handouts.teacher_view(ended.lid) == {**v1, "blanks": [
        {**v1["blanks"][0], "answered": 1}, *v1["blanks"][1:]
    ]}


def test_removing_a_handout(ended, conn):
    v1 = handouts.import_docx(ended.tid, ended.lid, sample_handout(), "loops.docx")
    _answer(ended.rid, ended.sid, v1["blanks"][0]["id"], "")  # cleared: not work
    handouts.remove(ended.tid, ended.lid)
    assert handouts.teacher_view(ended.lid) is None and handouts.summary(ended.lid) is None
    for table in ("handouts", "handout_sections", "blanks", "blank_answers"):
        assert _count(conn, table) == 0, table
    handouts.remove(ended.tid, ended.lid)  # nothing left to remove: nothing happens


def test_removing_is_refused_during_a_live_run(world):
    runs.end(world.rid)
    handouts.import_docx(world.tid, world.lid, sample_handout(), "loops.docx")
    runs.reopen(world.rid)
    with pytest.raises(Blocked, match=LIVE):
        handouts.remove(world.tid, world.lid)
    assert handouts.summary(world.lid) is not None


def test_removing_from_another_teachers_lesson_is_a_lookup_error(lesson):
    handouts.import_docx(lesson.tid, lesson.lid, sample_handout(), "loops.docx")
    with pytest.raises(LookupError):
        handouts.remove(teachers.create("t2", "pw"), lesson.lid)
    assert handouts.summary(lesson.lid) is not None


def test_deleting_a_lesson_with_answers_succeeds(ended, conn):
    view = handouts.import_docx(ended.tid, ended.lid, sample_handout(), "loops.docx")
    _answer(ended.rid, ended.sid, view["blanks"][0]["id"], "for")
    lessons.delete(ended.tid, ended.lid)
    for table in ("handouts", "handout_sections", "blanks", "blank_answers", "runs"):
        assert _count(conn, table) == 0, table


def test_an_answered_blank_cannot_be_deleted_behind_the_services_back(ended):
    view = handouts.import_docx(ended.tid, ended.lid, sample_handout(), "loops.docx")
    bid = view["blanks"][0]["id"]
    _answer(ended.rid, ended.sid, bid, "for")
    with pytest.raises(sqlite3.IntegrityError):
        _sql("DELETE FROM blanks WHERE id = ?", bid)
