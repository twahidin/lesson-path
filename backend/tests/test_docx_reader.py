"""The Word reader (plan 2, Task 5): one test per rule, named after it, plus the edge cases."""

import io
import json
import time
import zipfile

import pytest

from app.core.errors import UserFacingError
from app.services.docx_reader import (
    MONO_FONTS,
    NO_ANSWERS,
    NOT_DOCX,
    OLD_DOC,
    TOO_LARGE,
    DocxError,
    ReadHandout,
    ReadImage,
    blank_context,
    read_docx,
)
from docx_fixtures import (
    EMF_BYTES,
    WMF_BYTES,
    DocxBuilder,
    Run,
    Xml,
    bold,
    del_xml,
    equation_xml,
    field_xml,
    hl,
    hyperlink_xml,
    image_bytes,
    ins_xml,
    italic,
    mono,
    move_from_xml,
    object_xml,
    p_xml,
    png_bytes,
    r_xml,
    rezip,
    sample_handout,
    sdt_xml,
    shaded,
    simple_field_xml,
    tbl_xml,
    tc_xml,
    textbox_xml,
    tr_xml,
    vml_textbox_xml,
    without_numbering,
)



def read(doc: DocxBuilder) -> ReadHandout:
    return read_docx(doc.to_bytes())


def flat(runs: list[dict]) -> str:
    """A block's runs as one string: a blank is `[key]`, a line break is a newline."""
    out = []
    for run in runs:
        if "blank" in run:
            out.append(f"[{run['blank']}]")
        elif "br" in run:
            out.append("\n")
        else:
            out.append(run["text"])
    return "".join(out)


def blocks(h: ReadHandout) -> list[dict]:
    return [b for s in h.sections for b in s.blocks]


def texts(h: ReadHandout) -> list[str]:
    return [flat(b["runs"]) for b in blocks(h)]


def answers(h: ReadHandout) -> list[tuple[str, ...]]:
    return [b.answers for b in h.blanks]


def table_text(block: dict) -> list[list[str]]:
    return [[flat(cell) for cell in row] for row in block["rows"]]


def text_runs(h: ReadHandout) -> list[dict]:
    out = []
    for b in blocks(h):
        cells = [c for row in b["rows"] for c in row] if b["t"] == "table" else [b.get("runs", [])]
        out.extend(r for cell in cells for r in cell if "text" in r)
    return out


# --- Rule 1: order -------------------------------------------------------------------------


def test_order():
    doc = DocxBuilder()
    doc.paragraph("One")
    doc.table([["Two"]])
    doc.raw(sdt_xml(p_xml(r_xml("Three"))))
    doc.paragraph(
        Xml(
            r_xml("See ")
            + hyperlink_xml(r_xml("the site"))
            + r_xml(", page ")
            + simple_field_xml("PAGE", r_xml("7"))
            + r_xml(", ")
            + field_xml(' DATE \\@ "d-M-yyyy" ', r_xml("today"))
            + r_xml(", ")
            + sdt_xml(r_xml("chosen"))
            + ins_xml(r_xml(" added"))
            + del_xml(" removed")
            + move_from_xml(" moved away")
            + r_xml("\tend\nnext ")
            + "<w:r><w:t>a</w:t><w:cr/><w:t>b</w:t></w:r>"
        )
    )
    h = read(doc)
    out = blocks(h)
    assert [b["t"] for b in out] == ["p", "table", "p", "p"]
    assert flat(out[0]["runs"]) == "One"
    assert table_text(out[1]) == [["Two"]]
    assert flat(out[2]["runs"]) == "Three"
    assert flat(out[3]["runs"]) == "See the site, page 7, today, chosen added end\nnext a\nb"


def test_tracked_changes_count_inside_a_highlight():
    doc = DocxBuilder()
    tracked = ins_xml(r_xml("for", highlight="yellow")) + del_xml("while")
    doc.paragraph(Xml(r_xml("A ") + tracked + r_xml(" loop")))
    h = read(doc)
    assert texts(h) == ["A [1] loop"]
    assert answers(h) == [("for",)]


# --- Rule 2: text boxes --------------------------------------------------------------------


def test_text_boxes():
    doc = DocxBuilder()
    doc.paragraph(
        "Before",
        Xml(
            textbox_xml(
                p_xml(r_xml("Inside")), tbl_xml(tr_xml(tc_xml(p_xml(r_xml("Cell")))), cols=1)
            )
        ),
    )
    doc.paragraph("Middle", Xml(vml_textbox_xml(p_xml(r_xml("Old box")))))
    doc.paragraph("After")
    h = read(doc)
    out = blocks(h)
    assert [b["t"] for b in out] == ["p", "p", "table", "p", "p", "p"]
    paragraphs = [flat(b["runs"]) for b in out if b["t"] == "p"]
    assert paragraphs == ["Before", "Inside", "Middle", "Old box", "After"]
    assert table_text(out[2]) == [["Cell"]]


def test_text_box_text_follows_its_paragraph_once():
    doc = DocxBuilder()
    box = textbox_xml(p_xml(r_xml("Box: "), r_xml("zebra", highlight="yellow")), fallback=True)
    doc.paragraph("The answer is in the box.", Xml(box))
    doc.paragraph("Next.")
    h = read(doc)
    assert texts(h) == ["The answer is in the box.", "Box: [1]", "Next."]
    assert answers(h) == [("zebra",)]


# --- Rule 3: sections ----------------------------------------------------------------------


def test_sections():
    doc = DocxBuilder()
    doc.paragraph("Read this first.")
    doc.title("Unit 3")
    doc.heading("Loops", level=1)
    doc.paragraph("Loop text")
    doc.paragraph(bold("Bold, but headings exist"))
    doc.heading("While loops", level=2)
    doc.heading("A detail", level=3)
    doc.paragraph("Detail text")
    doc.para_style("Lesson Part", base="Heading 1")
    doc.paragraph("Custom part", style="Lesson Part")
    doc.paragraph("Custom text")
    doc.heading("", level=1)
    doc.paragraph("Still custom")
    h = read(doc)
    assert [s.heading for s in h.sections] == ["", "Unit 3", "Loops", "While loops", "Custom part"]
    assert [flat(b["runs"]) for b in h.sections[0].blocks] == ["Read this first."]
    assert h.sections[1].blocks == []
    assert [(b["t"], flat(b["runs"])) for b in h.sections[2].blocks] == [
        ("p", "Loop text"),
        ("p", "Bold, but headings exist"),
    ]
    assert [(b["t"], flat(b["runs"])) for b in h.sections[3].blocks] == [
        ("h", "A detail"),
        ("p", "Detail text"),
    ]
    assert [flat(b["runs"]) for b in h.sections[4].blocks] == ["Custom text", "Still custom"]


def test_sections_from_bold_paragraphs_when_no_heading_is_styled():
    doc = DocxBuilder()
    doc.char_style("Strong Words", bold=True)
    doc.paragraph("Read this first.")
    doc.paragraph(bold("Part A"))
    doc.paragraph("Text A")
    doc.paragraph(bold("Part "), Run("B", style="Strong Words"))
    doc.paragraph(bold("y" * 80))
    doc.paragraph(bold("x" * 81))
    doc.paragraph(bold("Half"), " bold")
    doc.bullet(bold("A bold item"))
    doc.table([[bold("A bold cell")]])
    doc.paragraph(bold("The answer is "), hl("bold", bold=True))
    doc.heading("A small heading", level=3)
    h = read(doc)
    assert [s.heading for s in h.sections] == ["", "Part A", "Part B", "y" * 80]
    assert [flat(b["runs"]) for b in h.sections[1].blocks] == ["Text A"]
    assert h.sections[2].blocks == []
    assert [b["t"] for b in h.sections[3].blocks] == ["p", "p", "li", "table", "p", "h"]
    assert flat(h.sections[3].blocks[4]["runs"]) == "The answer is [1]"
    assert answers(h) == [("bold",)]


def test_a_highlight_in_a_section_heading_stays_text():
    doc = DocxBuilder()
    doc.heading("Loops for ", hl("beginners"))
    doc.paragraph("Text")
    h = read(doc)
    assert [s.heading for s in h.sections] == ["Loops for beginners"]
    assert h.blanks == []
    assert h.warnings == [
        'The heading "Loops for beginners" has highlighted text. Headings can\'t hold blanks, so '
        "students will see it. Remove the highlight, or move the answer into the text below.",
        NO_ANSWERS,
    ]


def test_a_heading_without_a_highlight_gets_no_heading_warning():
    doc = DocxBuilder()
    doc.heading("Loops", hl("   "))
    doc.paragraph("A ", hl("for"), " loop.")
    assert read(doc).warnings == []


# --- Rule 4: highlight ---------------------------------------------------------------------


def test_highlight():
    doc = DocxBuilder()
    doc.paragraph("A ", hl("for"), " loop and a ", hl(" while "), " loop.")
    doc.paragraph(hl("pri"), hl("nt", bold=True), "(", hl("x", color="cyan"), ")")
    doc.paragraph(hl("one"), "-", hl("two"))
    doc.paragraph(
        hl("for"), " ", hl("each", italic=True), "  ", hl("loop", font="Consolas"), " here"
    )
    doc.paragraph(hl("   "), "spaces only")
    h = read(doc)
    assert texts(h) == [
        "A [1] loop and a  [2]  loop.",
        "[3]([4])",
        "[5]-[6]",
        "[7] here",
        "   spaces only",
    ]
    assert answers(h) == [
        ("for",), ("while",), ("print",), ("x",), ("one",), ("two",), ("for each  loop",)
    ]  # fmt: skip


def test_split_highlight_is_one_blank():
    doc = DocxBuilder()
    doc.paragraph("A ", hl("for"), hl(" ", color="none"), hl("loop", color="green"), " repeats.")
    h = read(doc)
    assert texts(h) == ["A [1] repeats."]
    assert answers(h) == [("for loop",)]


def test_spell_check_marks_do_not_split_a_highlight():
    doc = DocxBuilder()
    doc.paragraph(
        Xml(
            r_xml("A ")
            + r_xml("itera", highlight="yellow")
            + '<w:proofErr w:type="spellStart"/>'
            + r_xml("tion", highlight="yellow")
            + '<w:proofErr w:type="spellEnd"/>'
            + r_xml(" step")
        )
    )
    h = read(doc)
    assert texts(h) == ["A [1] step"]
    assert answers(h) == [("iteration",)]


def test_a_highlight_running_into_a_hyperlink_is_one_blank():
    doc = DocxBuilder()
    doc.paragraph(
        Xml(
            r_xml("Visit ")
            + r_xml("the ", highlight="yellow")
            + hyperlink_xml(r_xml("Python site", highlight="yellow"))
            + r_xml(" now")
        )
    )
    h = read(doc)
    assert texts(h) == ["Visit [1] now"]
    assert answers(h) == [("the Python site",)]


def test_highlight_by_shading_counts():
    doc = DocxBuilder()
    doc.paragraph(
        "Answer: ",
        shaded("zebra"),
        ", ",
        shaded("lion", fill="auto"),
        ", ",
        shaded("tiger", fill="FFFFFF"),
        ", ",
        shaded("puma", fill="ffffff"),
        ", ",
        shaded("lynx", fill="d9d9d9"),
    )
    h = read(doc)
    assert texts(h) == ["Answer: [1], lion, tiger, puma, [2]"]
    assert answers(h) == [("zebra",), ("lynx",)]


def test_no_highlight_and_cell_or_paragraph_shading_are_not_blanks():
    doc = DocxBuilder()
    doc.paragraph("Plain ", hl("words", color="none"))
    doc.raw(p_xml(r_xml("Shaded paragraph"), fill="FFFF00"))
    doc.raw(tbl_xml(tr_xml(tc_xml(p_xml(r_xml("Shaded cell")), fill="FFFF00")), cols=1))
    h = read(doc)
    assert h.blanks == []
    paragraph, shaded_paragraph, table = blocks(h)
    assert flat(paragraph["runs"]) == "Plain words"
    assert flat(shaded_paragraph["runs"]) == "Shaded paragraph"
    assert table_text(table) == [["Shaded cell"]]


# --- Rule 5: alternatives ------------------------------------------------------------------


def test_alternatives():
    doc = DocxBuilder()
    doc.paragraph(
        hl("loop / iteration / loop /  / repetition "),
        " and ",
        hl("km/h"),
        " and ",
        hl("a/ b"),
        " and ",
        hl("Loop / loop"),
    )
    h = read(doc)
    assert texts(h) == ["[1]  and [2] and [3] and [4]"]
    assert answers(h) == [
        ("loop", "iteration", "repetition"),
        ("km/h",),
        ("a/ b",),
        ("Loop", "loop"),
    ]


def test_code_blank_is_never_split():
    doc = DocxBuilder()
    doc.paragraph("Divide: ", hl("a / b", font="Consolas"))
    doc.paragraph("Either: ", hl("a / b"))
    h = read(doc)
    assert answers(h) == [("a / b",), ("a", "b")]
    assert [b.code for b in h.blanks] == [True, False]


# --- Rule 6: student copies ----------------------------------------------------------------


def test_student_copies():
    doc = DocxBuilder()
    doc.paragraph("The ____ loop runs ___ times; __init__ and __ stay.")
    doc.paragraph("Fill in: ", hl("_____"), " and ", hl("_"), ".")
    doc.paragraph("A ", hl("for"), " loop, then ______.")
    doc.paragraph("Split: ", "__", "__")
    h = read(doc)
    assert texts(h) == [
        "The [1] loop runs [2] times; __init__ and __ stay.",
        "Fill in: [3] and [4].",
        "A [5] loop, then [6].",
        "Split: [7]",
    ]
    assert answers(h) == [(), (), (), (), ("for",), (), ()]
    assert NO_ANSWERS not in h.warnings


# --- Rule 7: code --------------------------------------------------------------------------


def test_code():
    doc = DocxBuilder()
    doc.char_style("Listing Font", font="Courier New")
    doc.char_style("Inline Code")
    doc.para_style("Code Sample")
    doc.para_style("HTML Preformatted")
    doc.code("for i in range(3):", "    print(i)")
    doc.paragraph("Then:")
    doc.paragraph(Run("x = 1", style="Listing Font"))
    doc.paragraph()
    doc.paragraph(Run("y = 2", font="consolas"))
    doc.paragraph("Call ", Run("len()", style="Inline Code"), " on it.")
    doc.paragraph("Plain words", style="Code Sample")
    doc.paragraph("and")
    doc.paragraph("Also <pre>", style="HTML Preformatted")
    doc.paragraph("Last:")
    doc.paragraph(mono("total"), " ", mono("= ____"))
    h = read(doc)
    out = blocks(h)
    assert [(b["t"], flat(b["runs"])) for b in out] == [
        ("code", "for i in range(3):\n    print(i)"),
        ("p", "Then:"),
        ("code", "x = 1\n\ny = 2"),
        ("p", "Call len() on it."),
        ("code", "Plain words"),
        ("p", "and"),
        ("code", "Also <pre>"),
        ("p", "Last:"),
        ("code", "total = [1]"),
    ]
    assert [r.get("code", False) for r in out[3]["runs"]] == [False, True, False]
    assert [(b.answers, b.code) for b in h.blanks] == [((), True)]


@pytest.mark.parametrize(
    "font",
    [
        "Consolas", "Courier New", "Courier", "Lucida Console", "Menlo", "Monaco",
        "Source Code Pro", "Cascadia Code", "Cascadia Mono", "JetBrains Mono", "Fira Code",
        "Fira Mono", "Inconsolata", "DejaVu Sans Mono", "Roboto Mono", "Ubuntu Mono",
        "SF Mono", "Andale Mono",
    ],
)  # fmt: skip
def test_code_fonts_compare_case_insensitively(font):
    assert font in MONO_FONTS
    doc = DocxBuilder()
    doc.paragraph(mono("x = 1", font=font.upper()))
    doc.paragraph(mono("x = 1", font="Calibri"))
    assert [b["t"] for b in blocks(read(doc))] == ["code", "p"]


# --- Rule 8: lists -------------------------------------------------------------------------


def test_lists():
    doc = DocxBuilder()
    ordered = doc.numbering("decimal", "lowerLetter")
    bullets = doc.numbering("bullet", "none")
    doc.raw(p_xml(r_xml("one"), num_id=ordered))
    doc.raw(p_xml(r_xml("one a"), num_id=ordered, ilvl=1))
    doc.raw(p_xml(r_xml("dot"), num_id=bullets, ilvl=0))
    doc.raw(p_xml(r_xml("no mark"), num_id=bullets, ilvl=1))
    doc.raw(p_xml(r_xml("lost"), num_id=999, ilvl=0))
    doc.raw(p_xml(r_xml("level four"), num_id=ordered, ilvl=4))
    doc.raw(p_xml(r_xml("removed"), style_id="ListNumber", num_id=0))
    doc.raw(p_xml(r_xml("Numbered heading"), style_id="Heading1", num_id=ordered))
    h = read(doc)
    shape = [
        (b["t"], b.get("ordered"), b.get("level"), flat(b["runs"])) for b in h.sections[0].blocks
    ]
    assert shape == [
        ("li", True, 0, "one"),
        ("li", True, 1, "one a"),
        ("li", False, 0, "dot"),
        ("li", False, 1, "no mark"),
        ("li", False, 0, "lost"),
        ("li", False, 4, "level four"),
        ("p", None, None, "removed"),
    ]
    assert [s.heading for s in h.sections] == ["", "Numbered heading"]


def test_list_styles_are_lists():
    doc = DocxBuilder()
    apple = doc.bullet("apple")
    first = doc.numbered("first")
    assert apple._p.pPr.numPr is None and first._p.pPr.numPr is None
    h = read(doc)
    assert [{k: v for k, v in b.items() if k != "runs"} for b in blocks(h)] == [
        {"t": "li", "ordered": False, "level": 0},
        {"t": "li", "ordered": True, "level": 0},
    ]
    assert texts(h) == ["apple", "first"]


def test_lists_without_a_numbering_part_are_unordered():
    doc = DocxBuilder()
    doc.numbered("first")
    h = read_docx(without_numbering(doc.to_bytes()))
    assert [(b["t"], b["ordered"]) for b in blocks(h)] == [("li", False)]


# --- Rule 9: tables ------------------------------------------------------------------------


def test_tables():
    nested = tbl_xml(tr_xml(tc_xml(p_xml(r_xml("x"))), tc_xml(p_xml(r_xml("y")))))
    doc = DocxBuilder()
    doc.raw(
        tbl_xml(
            tr_xml(tc_xml(p_xml(r_xml("Header")), span=2)),
            tr_xml(
                tc_xml(p_xml(r_xml("Merged")), vmerge="restart"),
                tc_xml(p_xml(r_xml("a")), p_xml(r_xml("b"))),
            ),
            tr_xml(
                tc_xml(p_xml(r_xml("ghost")), vmerge="continue"),
                tc_xml(nested, p_xml(r_xml("after nest"))),
            ),
            tr_xml(
                tc_xml(p_xml(r_xml("Answer"))),
                tc_xml(p_xml(r_xml("the "), r_xml("zebra", highlight="yellow"))),
            ),
        )
    )
    h = read(doc)
    (table,) = blocks(h)
    assert table["t"] == "table"
    assert table_text(table) == [
        ["Header", ""],
        ["Merged", "a\nb"],
        ["", "x\ny\nafter nest"],
        ["Answer", "the [1]"],
    ]
    assert answers(h) == [("zebra",)]


def test_tables_skip_a_row_deleted_with_tracked_changes():
    doc = DocxBuilder()
    doc.raw(
        tbl_xml(
            tr_xml(tc_xml(p_xml(r_xml("kept"))), tc_xml(p_xml(r_xml("row")))),
            tr_xml(tc_xml(p_xml(r_xml("gone"))), tc_xml(p_xml(r_xml("row"))), deleted=True),
        )
    )
    (table,) = blocks(read(doc))
    assert table_text(table) == [["kept", "row"]]


# --- Rule 10: pictures and equations -------------------------------------------------------


def test_pictures_and_equations():
    png, jpeg, gif = png_bytes(), image_bytes("JPEG"), image_bytes("GIF")
    doc = DocxBuilder()
    doc.heading("Diagrams")
    doc.picture(png, alt="A red square")
    doc.paragraph("Inline ", doc.picture_run(jpeg), " and ", doc.picture_run(gif, alt="anim"))
    doc.picture(EMF_BYTES, content_type="image/x-emf", ext="emf")
    doc.heading("Maths")
    doc.paragraph("Solve ", Xml(equation_xml("x^2=4")), " for x.")
    doc.paragraph("And ", Xml(equation_xml("y=2")), ".")
    doc.table([["cell", [doc.picture_run(png, alt="in a cell")]]])
    h = read(doc)

    diagrams, maths = h.sections
    d = diagrams.blocks
    assert [b["t"] for b in d] == ["img", "p", "img", "img", "p"]
    assert d[0] == {"t": "img", "src": d[0]["src"], "alt": "A red square"}
    assert h.images[d[0]["src"]] == ReadImage(png, "image/png")
    assert flat(d[1]["runs"]) == "Inline  and "
    assert (d[2]["alt"], h.images[d[2]["src"]]) == ("", ReadImage(jpeg, "image/jpeg"))
    assert (d[3]["alt"], h.images[d[3]["src"]]) == ("anim", ReadImage(gif, "image/gif"))
    assert flat(d[4]["runs"]) == "[picture not shown]"

    m = maths.blocks
    assert [b["t"] for b in m] == ["p", "p", "table", "img"]
    assert [flat(b["runs"]) for b in m[:2]] == ["Solve [equation] for x.", "And [equation]."]
    assert table_text(m[2]) == [["cell", ""]]
    assert (m[3]["src"], m[3]["alt"]) == (d[0]["src"], "in a cell")
    assert len(h.images) == 3

    assert h.warnings == [
        'A picture in "Diagrams" is in EMF format, which browsers can\'t show. '
        "Save it as a PNG in Word and upload again.",
        'An equation in "Maths" can\'t be shown. Type it as text, or paste it as a picture.',
        NO_ANSWERS,
    ]


def test_old_embedded_objects_show_their_preview_or_a_warning():
    png = png_bytes()
    doc = DocxBuilder()
    doc.heading("Old maths")
    doc.paragraph("See ", Xml(object_xml(doc.image_part(WMF_BYTES, "image/x-wmf", "wmf"))))
    doc.paragraph(Xml(object_xml(doc.image_part(png, "image/png", "png"))))
    h = read(doc)
    out = blocks(h)
    assert [b["t"] for b in out] == ["p", "img"]
    assert flat(out[0]["runs"]) == "See [picture not shown]"
    assert h.images[out[1]["src"]] == ReadImage(png, "image/png")
    assert h.warnings[0] == (
        'A picture in "Old maths" is in WMF format, which browsers can\'t show. '
        "Save it as a PNG in Word and upload again."
    )


def test_warnings_before_the_first_heading_name_the_place():
    doc = DocxBuilder()
    doc.picture(EMF_BYTES, content_type="image/x-emf", ext="emf")
    doc.paragraph("Solve ", Xml(equation_xml()), ".")
    doc.heading("Later")
    doc.paragraph("A ", hl("for"), " loop.")
    h = read(doc)
    assert h.warnings == [
        "A picture before the first heading is in EMF format, which browsers can't show. "
        "Save it as a PNG in Word and upload again.",
        "An equation before the first heading can't be shown. "
        "Type it as text, or paste it as a picture.",
    ]


# --- Rule 11: bold and italic --------------------------------------------------------------


def test_bold_and_italic():
    doc = DocxBuilder()
    doc.char_style("Emph", italic=True)
    doc.char_style("Loud", bold=True)
    doc.char_style("Louder", base="Loud")
    doc.paragraph(
        bold("b"),
        italic("i"),
        Run("bi", bold=True, italic=True),
        Run("s", style="Emph"),
        Run("L", style="Loud"),
        Run("LL", style="Louder"),
        Run("off", style="Loud", bold=False),
        "plain",
    )
    (p,) = blocks(read(doc))
    assert [{k: v for k, v in r.items() if k != "id"} for r in p["runs"]] == [
        {"text": "b", "b": True},
        {"text": "i", "i": True},
        {"text": "bi", "b": True, "i": True},
        {"text": "s", "i": True},
        {"text": "LLL", "b": True},
        {"text": "offplain"},
    ]


# --- Rule 12: refusals ---------------------------------------------------------------------


def _zip(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return out.getvalue()


_EMPTY_DOCX = DocxBuilder().to_bytes()


@pytest.mark.parametrize(
    "data, message",
    [
        (b"", NOT_DOCX),
        (b"just some text, not a zip", NOT_DOCX),
        (_zip({"[Content_Types].xml": b"<Types/>", "word/other.xml": b"<x/>"}), NOT_DOCX),
        (rezip(_EMPTY_DOCX, replace={"word/document.xml": b"<w:document"}), NOT_DOCX),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504, OLD_DOC),
    ],
    ids=["empty", "not-a-zip", "no-document-xml", "broken-xml", "old-doc"],
)
def test_refusals(data, message):
    with pytest.raises(DocxError) as caught:
        read_docx(data)
    assert caught.value.message == message
    assert isinstance(caught.value, UserFacingError)


OLE_HEADER = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


def test_a_protected_word_file_is_refused_with_its_own_message():
    # Office stores a password- or label-protected .docx as an OLE file with this stream.
    stream = "EncryptedPackage".encode("utf-16-le")
    protected = OLE_HEADER + b"\x00" * 504 + stream + b"\x00" * 64
    with pytest.raises(DocxError) as caught:
        read_docx(protected)
    assert caught.value.message == (
        "That Word file is protected by a password or a sensitivity label. "
        "Remove the protection in Word, save it, and upload it again."
    )

    mentioned = OLE_HEADER + b"\x00" * 504 + b"EncryptedPackage" + b"\x00" * 64
    with pytest.raises(DocxError) as caught:
        read_docx(mentioned)
    assert caught.value.message == OLD_DOC


def test_zip_bomb_is_refused():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        with z.open("word/document.xml", "w", force_zip64=True) as member:
            chunk = b" " * (1 << 20)
            for _ in range(300):
                member.write(chunk)
    data = out.getvalue()
    assert len(data) < 5 * (1 << 20)
    with pytest.raises(DocxError) as caught:
        read_docx(data)
    assert caught.value.message == TOO_LARGE


# --- Rule 13: warnings ---------------------------------------------------------------------


def test_warnings():
    none = DocxBuilder()
    none.paragraph("Nothing to fill in.")
    assert read(none).warnings == [NO_ANSWERS]

    some = DocxBuilder()
    some.paragraph("A ", hl("for"), " loop.")
    assert read(some).warnings == []


# --- Across the rules ----------------------------------------------------------------------


def test_answers_never_appear_in_blocks():
    doc = DocxBuilder()
    doc.heading("Animals")
    doc.paragraph("A ", hl("zebracorn"), " is rare.")
    doc.paragraph("Also ", hl("unicorn / zebracorn"), ".")
    doc.paragraph("Split: ", hl("zebra"), hl("corn", bold=True, color="green"))
    doc.paragraph("Shaded: ", shaded("zebracorn"))
    doc.bullet("In a list: ", hl("zebracorn"))
    doc.heading("Small: ", hl("zebracorn"), level=3)
    doc.code([mono("x = "), hl("'zebracorn'", font="Consolas")])
    doc.table([["Cell", [hl("zebracorn")]]])
    doc.paragraph("Box", Xml(textbox_xml(p_xml(r_xml("zebracorn", highlight="yellow")))))
    h = read(doc)
    assert len(h.blanks) == 9
    assert all(any("zebracorn" in a for a in b.answers) for b in h.blanks)
    content = json.dumps([s.blocks for s in h.sections])
    assert "zebra" not in content
    assert "corn" not in content


def test_context_is_the_text_around_the_blank():
    doc = DocxBuilder()
    doc.paragraph(
        "Counting  Loops: a ",
        hl("FOR"),
        " loop repeats a block of code a FIXED number of times, ",
        hl("unlike"),
        " a ",
        hl("while"),
        "\tloop which repeats.",
    )
    doc.table([["Term", "Meaning"], ["Iteration", [hl("one pass")]]])
    h = read(doc)
    first, second, third, cell = h.blanks
    assert first.before == "counting loops: a"
    assert first.after == "loop repeats a block of code a fixed num"
    assert second.before == "a block of code a fixed number of times,"
    assert second.after == "a _ loop which repeats."
    assert third.before == "ock of code a fixed number of times, _ a"
    assert third.after == "loop which repeats."
    assert (cell.before, cell.after) == ("term meaning iteration", "")
    paragraph, table = blocks(h)
    assert blank_context(paragraph, 2) == (second.before, second.after)
    assert blank_context(table, 4) == (cell.before, cell.after)
    with pytest.raises(ValueError):
        blank_context(paragraph, 4)


def test_run_ids_are_unique():
    h = read_docx(sample_handout())
    ids = [r["id"] for r in text_runs(h)]
    assert len(ids) > 15
    assert sorted(ids) == list(range(1, len(ids) + 1))


def test_blank_keys_follow_reading_order():
    h = read_docx(sample_handout())
    seen = []
    for b in blocks(h):
        cells = [c for row in b["rows"] for c in row] if b["t"] == "table" else [b.get("runs", [])]
        seen.extend(r["blank"] for cell in cells for r in cell if "blank" in r)
    assert seen == [b.key for b in h.blanks] == list(range(1, 7))
    assert answers(h) == [
        ("for",),
        ("iteration", "pass"),
        ("print",),
        ("0, 1 and 2",),
        ("while",),
        ("how many times",),
    ]
    headings = [s.heading for s in h.sections]
    assert headings == ["Loops in Python", "Counting loops", "Condition loops"]


def _reference_context(block: dict, blank: int) -> tuple[str, str]:
    """The context by its definition, the slow way: the block's text before and after the
    blank, each folded on its own (other blanks as `_`), then cut to 40 characters."""
    cells = [c for row in block["rows"] for c in row] if block["t"] == "table" else [block["runs"]]
    before: list[str] = []
    after: list[str] = []
    side = before
    for cell in cells:
        if block["t"] == "table":
            side.append(" ")
        for run in cell:
            if "br" in run:
                side.append(" ")
            elif "blank" in run:
                if run["blank"] == blank and side is before:
                    side = after
                else:
                    side.append("_")
            else:
                side.append(run["text"])
    def fold(parts: list[str]) -> str:
        return " ".join("".join(parts).split()).casefold()

    return fold(before)[-40:].lstrip(), fold(after)[:40].rstrip()


def test_context_matches_its_definition_on_random_blocks():
    import random

    rng = random.Random(2026)
    alphabet = ["a", "B", "z", "ß", "İ", "Σ", "_", "/", " ", "  ", "\t", "\u00a0", "\u2028"]
    alphabet.append("\x1c")  # str.split() whitespace that is not obviously a space
    for trial in range(300):
        key = 0

        def runs() -> list[dict]:
            nonlocal key
            out: list[dict] = []
            for _ in range(rng.randint(0, 12)):
                kind = rng.random()
                if kind < 0.25:
                    key += 1
                    out.append({"blank": key})
                elif kind < 0.35:
                    out.append({"br": True})
                else:
                    text = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 30)))
                    out.append({"id": 0, "text": text})
            return out

        if trial % 3:
            block = {"t": "p", "runs": runs()}
        else:
            block = {"t": "table", "rows": [[runs() for _ in range(3)] for _ in range(3)]}
        for k in range(1, key + 1):
            assert blank_context(block, k) == _reference_context(block, k), (trial, k, block)


def _one_big_table(rows: int) -> bytes:
    doc = DocxBuilder()
    doc.raw(
        tbl_xml(
            *[
                tr_xml(
                    tc_xml(p_xml(r_xml(f"term {n}"))),
                    tc_xml(p_xml(r_xml("means "), r_xml(f"answer {n}", highlight="yellow"))),
                )
                for n in range(rows)
            ]
        )
    )
    return doc.to_bytes()


def test_a_table_with_3000_highlighted_rows_reads_in_under_a_second():
    data = _one_big_table(3000)
    start = time.perf_counter()
    h = read_docx(data)
    elapsed = time.perf_counter() - start
    assert len(h.blanks) == 3000
    last = h.blanks[-1]
    assert (last.before, last.after) == ("eans _ term 2998 means _ term 2999 means", "")
    assert elapsed < 1.0, f"{elapsed:.2f} s"


def test_a_paragraph_with_3000_blanks_reads_in_under_a_second():
    doc = DocxBuilder()
    doc.raw(
        p_xml(
            *[
                r_xml(f"word{n} ") + r_xml(f"Ans{n}", highlight="yellow") + r_xml(" ")
                for n in range(3000)
            ]
        )
    )
    data = doc.to_bytes()
    start = time.perf_counter()
    h = read_docx(data)
    elapsed = time.perf_counter() - start
    assert len(h.blanks) == 3000
    first = h.blanks[0]
    assert (first.before, first.after) == ("word0", "word1 _ word2 _ word3 _ word4 _ word5 _")
    assert elapsed < 1.0, f"{elapsed:.2f} s"


def _big_handout() -> tuple[bytes, int, int]:
    """About 2 MB: 60 sections (some 70 pages) of prose, lists, code and a table, written as raw
    XML with one run per word as Word often splits them, plus four pictures for the size."""
    body = []
    paragraphs = runs = 0
    for s in range(60):
        body.append(p_xml(r_xml(f"Section {s}"), style_id="Heading1"))
        paragraphs += 1
        runs += 1
        for n in range(12):
            words = [r_xml(w + " ") for w in f"Paragraph {n} of section {s} says a little".split()]
            words.insert(3, r_xml("answer", highlight="yellow"))
            words.insert(6, r_xml("bold", bold=True))
            body.append(p_xml(*words))
            paragraphs += 1
            runs += len(words)
        for n in range(5):
            item = [r_xml(f"item {n} "), r_xml("key", highlight="green")]
            body.append(p_xml(*item, style_id="ListBullet"))
            paragraphs += 1
            runs += 2
        for n in range(6):
            body.append(p_xml(r_xml(f"    x{n} = compute({n})", font="Consolas")))
            paragraphs += 1
            runs += 1
        rows = [
            tr_xml(
                tc_xml(p_xml(r_xml(f"r{r}"))),
                tc_xml(p_xml(r_xml("cell "), r_xml("ans", highlight="yellow"))),
            )
            for r in range(6)
        ]
        body.append(tbl_xml(*rows))
        paragraphs += 12
        runs += 18
    doc = DocxBuilder()
    doc.raw("".join(body))
    for _ in range(4):
        doc.picture(png_bytes(410, 410, noise=True), alt="noise")
    return doc.to_bytes(), paragraphs, runs


def test_a_two_megabyte_handout_reads_in_under_a_second():
    data, paragraphs, runs = _big_handout()
    assert 1_900_000 < len(data) < 2_600_000
    assert paragraphs > 2000 and runs > 9000
    start = time.perf_counter()
    h = read_docx(data)
    elapsed = time.perf_counter() - start
    assert len(h.sections) == 60
    assert len(h.blanks) == 60 * (12 + 5 + 6)
    assert elapsed < 1.0, f"{elapsed:.2f} s"
