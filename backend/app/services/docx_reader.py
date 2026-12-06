"""Read a Word teacher's copy (.docx) into handout sections and blanks.

The teacher writes each answer into the handout and highlights it. `read_docx` walks the
document in reading order and returns sections of JSON blocks (plan 2, "Formats shared across
tasks"). Every highlighted stretch becomes a blank run `{"blank": key}`, and its answers live
only in `ReadHandout.blanks`, so an answer never travels with the content. Pure parsing: no
database, no file store.

It works in three passes over python-docx's parsed XML (lxml, not python-docx's proxies, which
re-walk the XML for every property):
1. walk the body into a flat list of entries (a section heading, a block, or an empty
   paragraph), with the pictures and equations that need a warning noted on each;
2. group the entries into sections, merge neighbouring code paragraphs, and word the warnings
   with the heading of the section they fall in;
3. number the text runs and the blanks in reading order and work out each blank's context.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

import docx
from docx.opc.constants import RELATIONSHIP_TYPE as RT

from app.core.errors import UserFacingError

NOT_DOCX = "That file couldn't be read as a Word document (.docx)."
OLD_DOC = "That is an old Word file (.doc). Save it as .docx in Word and upload it again."
PROTECTED = (
    "That Word file is protected by a password or a sensitivity label. "
    "Remove the protection in Word, save it, and upload it again."
)
TOO_LARGE = "That Word file is too large to read."
NO_ANSWERS = "No answers were found. Highlight each answer in Word, then upload again."
NOT_SHOWN = "[picture not shown]"
EQUATION = "[equation]"

MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
_ENCRYPTED_PACKAGE = "EncryptedPackage".encode("utf-16-le")
CONTEXT_CHARS = 40
BOLD_HEADING_MAX = 80
MAX_SPAN = 64  # Word allows 63 columns; a larger gridSpan is a broken or hostile file

MONO_FONTS: frozenset[str] = frozenset(
    {
        "Consolas", "Courier New", "Courier", "Lucida Console", "Menlo", "Monaco",
        "Source Code Pro", "Cascadia Code", "Cascadia Mono", "JetBrains Mono", "Fira Code",
        "Fira Mono", "Inconsolata", "DejaVu Sans Mono", "Roboto Mono", "Ubuntu Mono", "SF Mono",
        "Andale Mono",
    }
)  # fmt: skip
_MONO = frozenset(name.casefold() for name in MONO_FONTS)
_NO_FILL = frozenset({"", "auto", "ffffff"})
_OFF = frozenset({"0", "false", "off"})
_UNDERSCORES = re.compile(r"(_{3,})")
_HEADING = re.compile(r"heading ([1-9])")


class DocxError(UserFacingError):
    """The file cannot be read as a Word document; the message says why, for the teacher."""


@dataclass(frozen=True)
class ReadBlank:
    key: int  # 1-based, in reading order
    answers: tuple[str, ...]  # () for a ____ blank
    code: bool
    before: str
    after: str


@dataclass(frozen=True)
class ReadSection:
    heading: str  # "" for what comes before the first heading
    blocks: list[dict]


@dataclass(frozen=True)
class ReadImage:
    data: bytes
    mime: str


@dataclass(frozen=True)
class ReadHandout:
    sections: list[ReadSection]
    blanks: list[ReadBlank]
    images: dict[str, ReadImage]  # an img block's `src` (the image key) -> its bytes
    warnings: list[str]  # sentences fit to show the teacher


def read_docx(data: bytes) -> ReadHandout:
    """Read a teacher's copy. Raises `DocxError` for a file that is not a readable .docx."""
    document = _open(data)
    reader = _Reader(document)
    reader.container(document.element.body, reader.entries)
    sections, warnings = _sections(reader.entries)
    numbering = _Numberer()
    read_sections = [
        ReadSection(heading, [numbering.block(b) for b in blocks]) for heading, blocks in sections
    ]
    if not numbering.blanks:
        warnings.append(NO_ANSWERS)
    return ReadHandout(read_sections, numbering.blanks, reader.images, warnings)


def blank_context(block: dict, blank: int) -> tuple[str, str]:
    """The text of `block` (a final JSON block) within 40 characters before and after the run
    `{"blank": blank}`: case-folded, whitespace collapsed, other blanks shown as `_`, and a
    table's cells read row by row. Raises `ValueError` if the blank is not in the block."""
    contexts = _contexts(block)
    if blank not in contexts:
        raise ValueError(f"blank {blank} is not in this block")
    return contexts[blank]


def _contexts(block: dict) -> dict[int, tuple[str, str]]:
    """Every blank's context in one pass, so the work is linear in the block's length.

    The block's text is folded once (whitespace collapsed, case-folded, every blank as `_`),
    noting where each blank's `_` lands. Folding the text before a blank on its own gives that
    fold up to the `_`, less one trailing space (the fold has no double spaces), and likewise
    after it; so each context is cut from at most 41 characters either side of the `_`."""
    parts: list[str] = []
    length = 0
    space = False  # whitespace seen since the last character written
    places: dict[int, int] = {}
    for run in _context_runs(block):
        if run is None or "br" in run:
            space = True
            continue
        blank = run.get("blank")
        if blank is not None:
            words: list[str] = ["_"]
            lead = trail = False
        else:
            text = run.get("text", "")
            if not text:
                continue
            words, lead, trail = text.split(), text[0].isspace(), text[-1].isspace()
        space = space or lead
        for n, word in enumerate(words):
            if (space or n) and length:
                parts.append(" ")
                length += 1
            if blank is not None:
                places.setdefault(blank, length)
            word = word.casefold()
            parts.append(word)
            length += len(word)
            space = False
        space = space or trail
    folded = "".join(parts)
    out: dict[int, tuple[str, str]] = {}
    for blank, at in places.items():
        before = folded[max(0, at - CONTEXT_CHARS - 1) : at].rstrip()
        after = folded[at + 1 : at + CONTEXT_CHARS + 2].lstrip()
        out[blank] = (before[-CONTEXT_CHARS:].lstrip(), after[:CONTEXT_CHARS].rstrip())
    return out


# ---------------------------------------------------------------------------------------------
# Opening the file (rule 12)


def _open(data: bytes):
    """python-docx's `Document`, after the checks that must come before any parsing."""
    if data[:4] == b"\xd0\xcf\x11\xe0":
        # An OLE compound file: an old .doc, or a .docx that Office encrypted (a password or a
        # sensitivity label), which it stores in an `EncryptedPackage` stream.
        if _ENCRYPTED_PACKAGE in data:
            raise DocxError(PROTECTED)
        raise DocxError(OLD_DOC)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = archive.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError, EOFError) as exc:
        raise DocxError(NOT_DOCX) from exc
    # zipfile stops a member at its declared size (and fails its CRC past it), so the declared
    # sizes bound what parsing can unpack.
    if sum(member.file_size for member in members) > MAX_UNZIPPED_BYTES:
        raise DocxError(TOO_LARGE)
    if not any(member.filename == "word/document.xml" for member in members):
        raise DocxError(NOT_DOCX)
    try:
        return docx.Document(io.BytesIO(data))
    except Exception as exc:  # an untrusted file: broken XML, a template's content type, ...
        raise DocxError(NOT_DOCX) from exc


# ---------------------------------------------------------------------------------------------
# Namespaces and tags

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_V = "urn:schemas-microsoft-com:vml"


def _w(name: str) -> str:
    return f"{{{_W}}}{name}"


P, TBL, TR, TC, SDT, SDT_CONTENT, SDT_PR, SDT_END_PR, CUSTOM_XML = map(
    _w, ("p", "tbl", "tr", "tc", "sdt", "sdtContent", "sdtPr", "sdtEndPr", "customXml")
)
PPR, RPR, TC_PR, TR_PR, P_STYLE, R_STYLE, NUM_PR, NUM_ID, ILVL = map(
    _w, ("pPr", "rPr", "tcPr", "trPr", "pStyle", "rStyle", "numPr", "numId", "ilvl")
)
R, T, TAB, PTAB, BR, CR, NO_BREAK_HYPHEN, DRAWING, PICT, OBJECT = map(
    _w, ("r", "t", "tab", "ptab", "br", "cr", "noBreakHyphen", "drawing", "pict", "object")
)
B, I, R_FONTS, HIGHLIGHT, SHD, DEL, MOVE_FROM = map(
    _w, ("b", "i", "rFonts", "highlight", "shd", "del", "moveFrom")
)
TXBX_CONTENT, GRID_SPAN, V_MERGE = map(_w, ("txbxContent", "gridSpan", "vMerge"))
STYLE, STYLE_ID, NAME, BASED_ON, TYPE, DEFAULT = map(
    _w, ("style", "styleId", "name", "basedOn", "type", "default")
)
ABSTRACT_NUM, ABSTRACT_NUM_ID, NUM, LVL, NUM_FMT = map(
    _w, ("abstractNum", "abstractNumId", "num", "lvl", "numFmt")
)
VAL, ASCII, H_ANSI, FILL = map(_w, ("val", "ascii", "hAnsi", "fill"))
MC_ALTERNATE, MC_CHOICE, MC_FALLBACK = (
    f"{{{_MC}}}{n}" for n in ("AlternateContent", "Choice", "Fallback")
)
M_OMATH = f"{{{_M}}}oMath"
A_BLIP = f"{{{_A}}}blip"
WP_DOC_PR = f"{{{_WP}}}docPr"
V_SHAPE, V_IMAGEDATA = f"{{{_V}}}shape", f"{{{_V}}}imagedata"
R_EMBED, R_ID = f"{{{_R}}}embed", f"{{{_R}}}id"

# Inside a paragraph, never read: properties, tracked deletions, the duplicate a
# `mc:AlternateContent` offers older readers, and text boxes (read after their paragraph).
_NOT_INLINE = frozenset({PPR, RPR, DEL, MOVE_FROM, MC_FALLBACK, SDT_PR, SDT_END_PR, TXBX_CONTENT})
_GRAPHICS = frozenset({DRAWING, PICT, OBJECT})


def _children(el, tags: tuple[str, ...]):
    """The children of `el` with one of `tags`, in order, looking through content controls
    (`w:sdt` -> `w:sdtContent`) and custom XML wrappers."""
    for child in el:
        tag = child.tag
        if tag in tags:
            yield child
        elif tag == SDT:
            content = child.find(SDT_CONTENT)
            if content is not None:
                yield from _children(content, tags)
        elif tag == CUSTOM_XML:
            yield from _children(child, tags)


def _on(el) -> bool:
    """A Word on/off property (`w:b`, `w:i`): present means on unless its value says off."""
    val = el.get(VAL)
    return val is None or val.casefold() not in _OFF


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _name(style) -> str:
    el = style.find(NAME)
    return (el.get(VAL) or "").casefold() if el is not None else ""


def _fonts(el) -> tuple[str, ...]:
    return tuple(f for f in (el.get(ASCII), el.get(H_ANSI)) if f)


def _is_mono(fonts: tuple[str, ...]) -> bool:
    return any(f.casefold() in _MONO for f in fonts)


def _is_code_name(name: str) -> bool:
    return "code" in name or name == "html preformatted"


# ---------------------------------------------------------------------------------------------
# Styles and numbering, resolved once per id


@dataclass(frozen=True, slots=True)
class _ParaStyle:
    level: int | None = None  # 0 for Title, n for Heading n
    code: bool = False
    has_numpr: bool = False
    num_id: str | None = None
    ilvl: str | None = None


@dataclass(frozen=True, slots=True)
class _CharStyle:
    b: bool | None = None
    i: bool | None = None
    mono: bool | None = None
    code: bool = False


class _Styles:
    def __init__(self, root) -> None:
        self._by_id: dict[str, object] = {}
        self.default_paragraph: str | None = None
        for style in root.iterchildren(STYLE):
            sid = style.get(STYLE_ID)
            if sid is None:
                continue
            self._by_id.setdefault(sid, style)
            default = (style.get(DEFAULT) or "").casefold()
            if style.get(TYPE) == "paragraph" and default in ("1", "true", "on"):
                self.default_paragraph = sid
        self._para: dict[str | None, _ParaStyle] = {}
        self._char: dict[str | None, _CharStyle] = {None: _CharStyle()}

    def _chain(self, sid: str | None) -> list:
        """The style and the styles it is based on, nearest first."""
        out: list = []
        seen: set[str] = set()
        while sid and sid not in seen and sid in self._by_id:
            seen.add(sid)
            style = self._by_id[sid]
            out.append(style)
            based = style.find(BASED_ON)
            sid = based.get(VAL) if based is not None else None
        return out

    def para(self, sid: str | None) -> _ParaStyle:
        if sid not in self._para:
            self._para[sid] = self._resolve_para(sid or self.default_paragraph)
        return self._para[sid]

    def char(self, sid: str | None) -> _CharStyle:
        if sid not in self._char:
            self._char[sid] = self._resolve_char(sid)
        return self._char[sid]

    def _resolve_para(self, sid: str | None) -> _ParaStyle:
        chain = self._chain(sid)
        names = [_name(style) for style in chain]
        level = None
        for name in names:
            if name == "title":
                level = 0
                break
            match = _HEADING.fullmatch(name)
            if match:
                level = int(match.group(1))
                break
        for style in chain:
            ppr = style.find(PPR)
            numpr = ppr.find(NUM_PR) if ppr is not None else None
            if numpr is not None:
                num_id, ilvl = _numpr(numpr)
                return _ParaStyle(level, any(map(_is_code_name, names)), True, num_id, ilvl)
        return _ParaStyle(level, any(map(_is_code_name, names)))

    def _resolve_char(self, sid: str) -> _CharStyle:
        b = i = mono = None
        code = False
        for style in self._chain(sid):
            code = code or _is_code_name(_name(style))
            rpr = style.find(RPR)
            if rpr is None:
                continue
            if b is None and (el := rpr.find(B)) is not None:
                b = _on(el)
            if i is None and (el := rpr.find(I)) is not None:
                i = _on(el)
            if mono is None and (el := rpr.find(R_FONTS)) is not None and _fonts(el):
                mono = _is_mono(_fonts(el))
        return _CharStyle(b, i, mono, code)


def _numpr(numpr) -> tuple[str | None, str | None]:
    num_id, ilvl = numpr.find(NUM_ID), numpr.find(ILVL)
    return (
        num_id.get(VAL) if num_id is not None else None,
        ilvl.get(VAL) if ilvl is not None else None,
    )


class _Numbering:
    """Which list levels are numbered. Any lookup that fails reads as a bulleted list."""

    def __init__(self, root) -> None:
        self._levels: dict[str | None, dict[int, str | None]] = {}
        self._nums: dict[str | None, str | None] = {}
        if root is None:
            return
        for abstract in root.iterchildren(ABSTRACT_NUM):
            levels = {}
            for lvl in abstract.iterchildren(LVL):
                ilvl, fmt = _int(lvl.get(ILVL)), lvl.find(NUM_FMT)
                if ilvl is not None and fmt is not None:
                    levels[ilvl] = fmt.get(VAL)
            self._levels[abstract.get(ABSTRACT_NUM_ID)] = levels
        for num in root.iterchildren(NUM):
            ref = num.find(ABSTRACT_NUM_ID)
            if ref is not None:
                self._nums[num.get(NUM_ID)] = ref.get(VAL)

    def ordered(self, num_id: str | None, level: int) -> bool:
        fmt = self._levels.get(self._nums.get(num_id), {}).get(level)
        return fmt is not None and fmt not in ("bullet", "none")


# ---------------------------------------------------------------------------------------------
# Pass 1: the body as entries


@dataclass(slots=True)
class _Piece:
    """A stretch of one run's text (or a line break) with the formatting that matters."""

    text: str
    br: bool = False
    b: bool = False
    i: bool = False
    code: bool = False
    hl: bool = False


@dataclass(slots=True)
class _Text:
    text: str
    b: bool
    i: bool
    code: bool


@dataclass(slots=True)
class _Blank:
    answers: tuple[str, ...]
    code: bool


class _Br:
    __slots__ = ()


_BR = _Br()


@dataclass(frozen=True, slots=True)
class _Picture:
    key: str
    alt: str


@dataclass(slots=True)
class _Line:
    """One paragraph's text, plus what comes after it (pictures, text boxes) and its notes."""

    pieces: list[_Piece] = field(default_factory=list)
    extras: list = field(default_factory=list)  # _Picture, or a text box's w:txbxContent
    # ("picture", TYPE), ("equation", "") or ("heading", ""): each becomes a warning in pass 2
    notes: list[tuple[str, str]] = field(default_factory=list)

    def add(self, text: str, fmt: tuple[bool, bool, bool, bool]) -> None:
        self.pieces.append(_Piece(text, False, *fmt))

    def br(self) -> None:
        self.pieces.append(_Piece("", True))

    def placeholder(self, text: str, note: tuple[str, str]) -> None:
        self.pieces.append(_Piece(text))
        self.notes.append(note)


@dataclass(slots=True)
class _Entry:
    """A section heading (Title, Heading 1-2), a block, or neither (an empty paragraph)."""

    heading: str | None = None
    block: dict | None = None
    bold: str | None = None  # the text, if this paragraph could head a section by being bold
    notes: list[tuple[str, str]] = field(default_factory=list)


class _Reader:
    def __init__(self, document) -> None:
        part = document.part
        self._styles = _Styles(document.styles.element)
        try:
            numbering = part.part_related_by(RT.NUMBERING).element
        except (KeyError, AttributeError):
            numbering = None
        self._numbering = _Numbering(numbering)
        self._related = part.related_parts
        self.images: dict[str, ReadImage] = {}
        self.entries: list[_Entry] = []

    # -- blocks (rules 1, 2, 3, 7, 8) --

    def container(self, el, sink: list[_Entry]) -> None:
        """A body, content control or text box: its paragraphs and tables in order."""
        for child in _children(el, (P, TBL)):
            if child.tag == P:
                self._paragraph(child, sink)
            else:
                self._table(child, sink)

    def _paragraph(self, p, sink: list[_Entry]) -> None:
        ppr = p.find(PPR)
        style = self._para_style(ppr)
        line = self._line(p, style.code)
        if style.level is not None and style.level <= 2:
            # A section heading is a plain string and cannot hold a blank: its highlight stays
            # visible text, so the teacher is told.
            heading = _collapse(_plain(line.pieces))
            notes = line.notes
            if any(p.hl and p.text.strip() for p in line.pieces):
                notes = [("heading", ""), *notes]
            sink.append(_Entry(heading=heading, notes=notes) if heading else _Entry())
        else:
            runs = _runs(line.pieces)
            if _has_content(runs):
                sink.append(self._block(runs, ppr, style, line.notes))
            else:
                sink.append(_Entry())
        self._extras(line.extras, sink)

    def _block(self, runs: list, ppr, style: _ParaStyle, notes) -> _Entry:
        if style.level is not None:
            return _Entry(block={"t": "h", "runs": runs}, notes=notes)
        listed = self._list(ppr, style)
        if listed is not None:
            ordered, level = listed
            block = {"t": "li", "ordered": ordered, "level": level, "runs": runs}
            return _Entry(block=block, notes=notes)
        if _all_code(runs):
            return _Entry(block={"t": "code", "runs": runs}, notes=notes)
        return _Entry(block={"t": "p", "runs": runs}, bold=_bold_heading(runs), notes=notes)

    def _list(self, ppr, style: _ParaStyle) -> tuple[bool, int] | None:
        """(ordered, level) for a list paragraph. `numId` 0 is how Word takes numbering off."""
        numpr = ppr.find(NUM_PR) if ppr is not None else None
        if numpr is None and not style.has_numpr:
            return None
        num_id, ilvl = _numpr(numpr) if numpr is not None else (None, None)
        if num_id is None:
            num_id = style.num_id
        if ilvl is None:
            ilvl = style.ilvl
        if num_id == "0":
            return None
        level = min(max(_int(ilvl) or 0, 0), 8)
        return self._numbering.ordered(num_id, level), level

    def _para_style(self, ppr) -> _ParaStyle:
        el = ppr.find(P_STYLE) if ppr is not None else None
        return self._styles.para(el.get(VAL) if el is not None else None)

    def _extras(self, extras: list, sink: list[_Entry]) -> None:
        for extra in extras:
            if isinstance(extra, _Picture):
                sink.append(_Entry(block={"t": "img", "src": extra.key, "alt": extra.alt}))
            else:
                self.container(extra, sink)

    # -- tables (rule 9) --

    def _table(self, tbl, sink: list[_Entry]) -> None:
        pictures: list[_Picture] = []
        notes: list[tuple[str, str]] = []
        rows = [
            self._row(tr, pictures, notes)
            for tr in _children(tbl, (TR,))
            if not _deleted_row(tr)
        ]
        if rows:
            sink.append(_Entry(block={"t": "table", "rows": rows}, notes=notes))
        self._extras(pictures, sink)

    def _row(self, tr, pictures: list, notes: list) -> list[list]:
        row: list[list] = []
        for tc in _children(tr, (TC,)):
            span, continued = _merge(tc)
            if continued:
                row.extend([] for _ in range(span))
                continue
            cell: list = []
            for line in self._cell_lines(tc, pictures, notes):
                if cell:
                    cell.append(_BR)
                cell.extend(line)
            row.append(cell)
            row.extend([] for _ in range(span - 1))
        return row

    def _cell_lines(self, el, pictures: list, notes: list) -> list[list]:
        """The run lists of a cell's paragraphs, with nested tables and text boxes flattened
        in; pictures are collected to follow the table."""
        lines: list[list] = []
        for child in _children(el, (P, TBL)):
            if child.tag == TBL:
                for tr in _children(child, (TR,)):
                    if not _deleted_row(tr):
                        for tc in _children(tr, (TC,)):
                            if not _merge(tc)[1]:
                                lines.extend(self._cell_lines(tc, pictures, notes))
                continue
            line = self._line(child, self._para_style(child.find(PPR)).code)
            runs = _runs(line.pieces)
            if _has_content(runs):
                lines.append(runs)
            notes.extend(line.notes)
            for extra in line.extras:
                if isinstance(extra, _Picture):
                    pictures.append(extra)
                else:
                    lines.extend(self._cell_lines(extra, pictures, notes))
        return lines

    # -- inside a paragraph (rules 1, 4, 7, 10, 11) --

    def _line(self, p, para_code: bool) -> _Line:
        line = _Line()
        self._inline(p, para_code, line)
        return line

    def _inline(self, el, para_code: bool, line: _Line) -> None:
        """The runs of a paragraph in order, through hyperlinks, fields, content controls and
        tracked insertions; never into deletions, fallbacks or text boxes."""
        for child in el:
            tag = child.tag
            if tag == R:
                self._run_content(child, self._format(child.find(RPR), para_code), line)
            elif tag == M_OMATH:
                line.placeholder(EQUATION, ("equation", ""))
            elif tag == MC_ALTERNATE:
                choice = child.find(MC_CHOICE)
                if choice is not None:
                    self._inline(choice, para_code, line)
            elif isinstance(tag, str) and tag not in _NOT_INLINE:
                self._inline(child, para_code, line)

    def _run_content(self, el, fmt: tuple[bool, bool, bool, bool], line: _Line) -> None:
        for child in el:
            tag = child.tag
            if tag == T:
                if child.text:
                    line.add(child.text, fmt)
            elif tag == TAB or tag == PTAB:
                line.add(" ", fmt)
            elif tag == BR or tag == CR:
                line.br()
            elif tag == NO_BREAK_HYPHEN:
                line.add("-", fmt)
            elif tag in _GRAPHICS:
                self._graphic(child, line, "")
            elif tag == MC_ALTERNATE:
                choice = child.find(MC_CHOICE)
                if choice is not None:
                    self._run_content(choice, fmt, line)

    def _format(self, rpr, para_code: bool) -> tuple[bool, bool, bool, bool]:
        """(bold, italic, code, highlighted) for a run: its own properties, then its
        character style's."""
        b = i = style_id = None
        fonts: tuple[str, ...] = ()
        hl = False
        if rpr is not None:
            for child in rpr:
                tag = child.tag
                if tag == R_STYLE:
                    style_id = child.get(VAL)
                elif tag == B:
                    b = _on(child)
                elif tag == I:
                    i = _on(child)
                elif tag == R_FONTS:
                    fonts = _fonts(child)
                elif tag == HIGHLIGHT:
                    hl = hl or (child.get(VAL) or "").casefold() != "none"
                elif tag == SHD:
                    hl = hl or (child.get(FILL) or "").casefold() not in _NO_FILL
        char = self._styles.char(style_id)
        mono = _is_mono(fonts) if fonts else bool(char.mono)
        return (
            bool(char.b) if b is None else b,
            bool(char.i) if i is None else i,
            mono or char.code or para_code,
            hl,
        )

    # -- pictures and equations (rule 10) --

    def _graphic(self, el, line: _Line, alt: str) -> None:
        """A drawing, VML picture or embedded object: its pictures and text boxes (of an
        `mc:AlternateContent`, only the Choice: the Fallback repeats it for older readers)."""
        for child in el:
            tag = child.tag
            if not isinstance(tag, str):
                continue
            if tag == TXBX_CONTENT:
                line.extras.append(child)
            elif tag == WP_DOC_PR:
                alt = child.get("descr") or ""
            elif tag == A_BLIP:
                self._picture(child.get(R_EMBED), alt, line)
            elif tag == V_IMAGEDATA:
                self._picture(child.get(R_ID), alt, line)
            elif tag == MC_ALTERNATE:
                choice = child.find(MC_CHOICE)
                if choice is not None:
                    self._graphic(choice, line, alt)
            elif tag == V_SHAPE:
                self._graphic(child, line, child.get("alt") or alt)
            else:
                self._graphic(child, line, alt)

    def _picture(self, rid: str | None, alt: str, line: _Line) -> None:
        part = self._related.get(rid) if rid else None
        if part is None:
            return
        blob = part.blob
        mime = _image_mime(blob)
        if mime is None:
            line.placeholder(NOT_SHOWN, ("picture", _type_name(part)))
            return
        key = str(part.partname).lstrip("/")
        self.images.setdefault(key, ReadImage(blob, mime))
        line.extras.append(_Picture(key, alt))


def _deleted_row(tr) -> bool:
    trpr = tr.find(TR_PR)
    return trpr is not None and trpr.find(DEL) is not None


def _merge(tc) -> tuple[int, bool]:
    """(columns spanned, whether this is a vertical merge's continuation)."""
    tcpr = tc.find(TC_PR)
    if tcpr is None:
        return 1, False
    span_el, vmerge = tcpr.find(GRID_SPAN), tcpr.find(V_MERGE)
    span = _int(span_el.get(VAL)) if span_el is not None else None
    span = min(max(span or 1, 1), MAX_SPAN)
    return span, vmerge is not None and vmerge.get(VAL) in (None, "continue")


def _image_mime(blob: bytes) -> str | None:
    """PNG, JPEG or GIF, by the bytes themselves (a part's declared type can be wrong)."""
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if blob.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def _type_name(part) -> str:
    """"EMF" for image/x-emf, "SVG" for image/svg+xml, "TIFF" for image/tiff."""
    subtype = (part.content_type or "").casefold().rpartition("/")[2]
    subtype = subtype.partition("+")[0].removeprefix("x-")
    return (subtype or part.partname.ext or "unknown").upper()


# ---------------------------------------------------------------------------------------------
# Runs: highlights into blanks (rules 4, 5, 6)


def _runs(pieces: list[_Piece]) -> list:
    """A paragraph's pieces as runs (`_Text`, `_Blank`, `_BR`). Highlighted pieces that touch
    become one blank, across formatting changes and unhighlighted whitespace."""
    out: list = []
    i, n = 0, len(pieces)
    while i < n:
        piece = pieces[i]
        if piece.br:
            out.append(_BR)
            i += 1
        elif not piece.hl:
            out.append(_Text(piece.text, piece.b, piece.i, piece.code))
            i += 1
        else:
            end, k = i, i + 1
            while k < n and not pieces[k].br and (pieces[k].hl or not pieces[k].text.strip()):
                if pieces[k].hl:
                    end = k
                k += 1
            _add_blank(pieces[i : end + 1], out)
            i = end + 1
    return _trim(_underscores(_coalesce(out)))


def _add_blank(stretch: list[_Piece], out: list) -> None:
    text = "".join(p.text for p in stretch)
    core = text.strip()
    if not core:  # highlighted spaces are not an answer
        out.extend(_Text(p.text, p.b, p.i, p.code) for p in stretch)
        return
    first, last = stretch[0], stretch[-1]
    lead, trail = text[: len(text) - len(text.lstrip())], text[len(text.rstrip()) :]
    if lead:
        out.append(_Text(lead, first.b, first.i, first.code))
    code = all(p.code for p in stretch if p.text.strip())
    out.append(_Blank(_answers(core, code), code))
    if trail:
        out.append(_Text(trail, last.b, last.i, last.code))


def _answers(core: str, code: bool) -> tuple[str, ...]:
    if all(c == "_" or c.isspace() for c in core):  # a highlighted student-copy line
        return ()
    if code:  # `a / b` is Python
        return (core,)
    answers: list[str] = []
    for answer in core.split(" / "):
        answer = answer.strip()
        if answer and answer not in answers:
            answers.append(answer)
    return tuple(answers)


def _coalesce(runs: list) -> list:
    """Join neighbouring text runs with the same formatting; drop empty ones."""
    out: list = []
    for run in runs:
        if isinstance(run, _Text):
            if not run.text:
                continue
            prev = out[-1] if out else None
            if isinstance(prev, _Text) and (prev.b, prev.i, prev.code) == (run.b, run.i, run.code):
                out[-1] = _Text(prev.text + run.text, prev.b, prev.i, prev.code)
                continue
        out.append(run)
    return out


def _underscores(runs: list) -> list:
    """Three or more underscores in unhighlighted text: a blank with no answers yet."""
    out: list = []
    for run in runs:
        if not (isinstance(run, _Text) and "___" in run.text):
            out.append(run)
            continue
        for k, part in enumerate(_UNDERSCORES.split(run.text)):
            if k % 2:
                out.append(_Blank((), run.code))
            elif part:
                out.append(_Text(part, run.b, run.i, run.code))
    return out


def _trim(runs: list) -> list:
    start, end = 0, len(runs)
    while start < end and runs[start] is _BR:
        start += 1
    while end > start and runs[end - 1] is _BR:
        end -= 1
    return runs[start:end]


def _content(runs: list) -> list:
    return [r for r in runs if isinstance(r, _Blank) or (isinstance(r, _Text) and r.text.strip())]


def _has_content(runs: list) -> bool:
    return bool(_content(runs))


def _all_code(runs: list) -> bool:
    content = _content(runs)
    return bool(content) and all(r.code for r in content)


def _bold_heading(runs: list) -> str | None:
    """The text, if every word of the paragraph is bold, it holds no blank, and it is at most
    80 characters: a section heading in a document that styles none."""
    content = _content(runs)
    if not content or not all(isinstance(r, _Text) and r.b for r in content):
        return None
    text = _collapse("".join(r.text if isinstance(r, _Text) else " " for r in runs))
    return text if len(text) <= BOLD_HEADING_MAX else None


def _plain(pieces: list[_Piece]) -> str:
    return "".join(" " if p.br else p.text for p in pieces)


def _collapse(text: str) -> str:
    return " ".join(text.split())


# ---------------------------------------------------------------------------------------------
# Pass 2: sections, code merging and warnings (rules 3, 7, 10)


def _sections(entries: list[_Entry]) -> tuple[list[tuple[str, list[dict]]], list[str]]:
    styled = any(e.heading is not None for e in entries)
    sections: list[tuple[str, list[dict]]] = []
    warnings: list[str] = []
    heading = ""
    blocks: list[dict] | None = None
    gap = 0  # empty paragraphs since the last block: blank lines inside merged code
    for entry in entries:
        start = entry.heading if styled else entry.bold
        if start is not None:
            heading, blocks, gap = start, [], 0
            sections.append((heading, blocks))
        elif entry.block is None:
            gap += 1
            continue
        else:
            if blocks is None:
                blocks = []
                sections.append(("", blocks))
            block = entry.block
            if block["t"] == "code" and blocks and blocks[-1]["t"] == "code":
                blocks[-1]["runs"].extend([_BR] * (gap + 1) + block["runs"])
            else:
                blocks.append(block)
            gap = 0
        warnings.extend(_warning(kind, detail, heading) for kind, detail in entry.notes)
    return sections, list(dict.fromkeys(warnings))


def _warning(kind: str, detail: str, heading: str) -> str:
    """The sentence for a note, placed by the heading of the section it falls in."""
    if kind == "heading":
        return (
            f'The heading "{heading}" has highlighted text. Headings can\'t hold blanks, so '
            "students will see it. Remove the highlight, or move the answer into the text below."
        )
    place = f'in "{heading}"' if heading else "before the first heading"
    if kind == "picture":
        return (
            f"A picture {place} is in {detail} format, which browsers can't show. "
            "Save it as a PNG in Word and upload again."
        )
    return f"An equation {place} can't be shown. Type it as text, or paste it as a picture."


# ---------------------------------------------------------------------------------------------
# Pass 3: run ids, blank keys and context


class _Numberer:
    """Turns internal runs into JSON runs: text runs get ids from 1 and blanks get keys from
    1, both in reading order."""

    def __init__(self) -> None:
        self.next_id = 1
        self.blanks: list[ReadBlank] = []

    def block(self, block: dict) -> dict:
        found: list[tuple[int, _Blank]] = []
        if block["t"] == "table":
            rows = [[self._runs(cell, found) for cell in row] for row in block["rows"]]
            out = {"t": "table", "rows": rows}
        elif "runs" in block:
            out = {**block, "runs": self._runs(block["runs"], found)}
        else:
            out = dict(block)
        contexts = _contexts(out) if found else {}
        for key, blank in found:
            before, after = contexts[key]
            self.blanks.append(ReadBlank(key, blank.answers, blank.code, before, after))
        return out

    def _runs(self, runs: list, found: list) -> list[dict]:
        out: list[dict] = []
        for run in runs:
            if run is _BR:
                out.append({"br": True})
            elif isinstance(run, _Blank):
                key = len(self.blanks) + len(found) + 1
                found.append((key, run))
                out.append({"blank": key})
            else:
                text: dict = {"id": self.next_id, "text": run.text}
                self.next_id += 1
                if run.b:
                    text["b"] = True
                if run.i:
                    text["i"] = True
                if run.code:
                    text["code"] = True
                out.append(text)
        return out


def _context_runs(block: dict):
    """A block's runs in reading order; `None` between table cells."""
    if block["t"] == "table":
        for row in block["rows"]:
            for cell in row:
                yield None
                yield from cell
    else:
        yield from block.get("runs", [])
