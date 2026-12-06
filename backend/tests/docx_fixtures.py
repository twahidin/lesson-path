"""Build Word (.docx) files in memory, for tests, seeds and end-to-end fixtures.

`DocxBuilder` writes through python-docx; whatever python-docx cannot write (tracked changes,
text boxes, equations, foreign pictures, merged cells) goes in as raw WordprocessingML through
the `*_xml` helpers, which declare every namespace they use for you.

    doc = DocxBuilder()
    doc.heading("Loops")
    doc.paragraph("A ", hl("for"), " loop repeats a block of code.")
    doc.code("for i in range(3):", "    print(i)")
    doc.paragraph(Xml(r_xml("See ") + hyperlink_xml(r_xml("the site"))))
    data = doc.to_bytes()

A paragraph is built from parts: a `str` (plain text), a `Run` (formatted text; `hl`, `shaded`,
`bold`, `italic` and `mono` make the common ones) or an `Xml` (raw run-level XML, appended as
is). Builder methods take style *names*; raw XML takes style *ids* (python-docx makes the id
from the name without spaces: "Code Sample" -> "CodeSample").
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from xml.sax.saxutils import escape, quoteattr

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part as OpcPart
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from PIL import Image

NAMESPACES = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
}
_NSDECLS = " ".join(f'xmlns:{prefix}="{uri}"' for prefix, uri in NAMESPACES.items())
_DATE = "2026-12-06T00:00:00Z"
EMU_PER_INCH = 914400


# ---------------------------------------------------------------------------------------------
# Parts of a paragraph


@dataclass(frozen=True)
class Run:
    """Formatted text. `highlight` is a Word highlight value ("yellow", "green", "none", ...);
    `fill` is run shading (`rPr/w:shd/@w:fill`), the way Google Docs exports a highlight;
    `bold` / `italic` False write an explicit "off"; `style` is a character style name."""

    text: str
    highlight: str | None = None
    fill: str | None = None
    bold: bool | None = None
    italic: bool | None = None
    font: str | None = None
    style: str | None = None


@dataclass(frozen=True)
class Xml:
    """Raw run-level XML (one or more elements) appended to the paragraph as it stands."""

    xml: str


Part = str | Run | Xml


def hl(text: str, color: str = "yellow", **kw) -> Run:
    """Highlighted text: how a teacher marks an answer."""
    return Run(text, highlight=color, **kw)


def shaded(text: str, fill: str = "FFFF00", **kw) -> Run:
    return Run(text, fill=fill, **kw)


def bold(text: str, **kw) -> Run:
    return Run(text, bold=True, **kw)


def italic(text: str, **kw) -> Run:
    return Run(text, italic=True, **kw)


def mono(text: str, font: str = "Consolas", **kw) -> Run:
    return Run(text, font=font, **kw)


# ---------------------------------------------------------------------------------------------
# Raw WordprocessingML


def _text_xml(text: str) -> str:
    """`\\t` becomes `w:tab` and `\\n` becomes `w:br`."""
    out = []
    for i, line in enumerate(text.split("\n")):
        if i:
            out.append("<w:br/>")
        for j, chunk in enumerate(line.split("\t")):
            if j:
                out.append("<w:tab/>")
            if chunk:
                out.append(f'<w:t xml:space="preserve">{escape(chunk)}</w:t>')
    return "".join(out)


def r_xml(
    text: str,
    *,
    highlight: str | None = None,
    fill: str | None = None,
    font: str | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    style_id: str | None = None,
) -> str:
    """One `w:r`. `\\t` in `text` becomes `w:tab` and `\\n` becomes `w:br`."""
    props = []
    if style_id:
        props.append(f"<w:rStyle w:val={quoteattr(style_id)}/>")
    if font:
        props.append(f"<w:rFonts w:ascii={quoteattr(font)} w:hAnsi={quoteattr(font)}/>")
    if bold is not None:
        props.append("<w:b/>" if bold else '<w:b w:val="0"/>')
    if italic is not None:
        props.append("<w:i/>" if italic else '<w:i w:val="0"/>')
    if highlight:
        props.append(f"<w:highlight w:val={quoteattr(highlight)}/>")
    if fill:
        props.append(f'<w:shd w:val="clear" w:color="auto" w:fill={quoteattr(fill)}/>')
    rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
    return f"<w:r>{rpr}{_text_xml(text)}</w:r>"


def p_xml(
    *inner: str,
    style_id: str | None = None,
    num_id: int | None = None,
    ilvl: int | None = None,
    fill: str | None = None,
) -> str:
    """One `w:p` around run-level XML. `num_id` / `ilvl` write a `numPr`; `fill` shades the
    whole paragraph (`pPr/w:shd`)."""
    props = []
    if style_id:
        props.append(f"<w:pStyle w:val={quoteattr(style_id)}/>")
    if num_id is not None or ilvl is not None:
        lvl = f'<w:ilvl w:val="{ilvl}"/>' if ilvl is not None else ""
        num = f'<w:numId w:val="{num_id}"/>' if num_id is not None else ""
        props.append(f"<w:numPr>{lvl}{num}</w:numPr>")
    if fill:
        props.append(f'<w:shd w:val="clear" w:color="auto" w:fill={quoteattr(fill)}/>')
    ppr = f"<w:pPr>{''.join(props)}</w:pPr>" if props else ""
    return f"<w:p>{ppr}{''.join(inner)}</w:p>"


def hyperlink_xml(*runs: str) -> str:
    """An internal hyperlink (to a bookmark), so it needs no relationship."""
    return f'<w:hyperlink w:anchor="top" w:history="1">{"".join(runs)}</w:hyperlink>'


def ins_xml(*runs: str) -> str:
    """A tracked insertion."""
    return f'<w:ins w:id="901" w:author="Teacher" w:date="{_DATE}">{"".join(runs)}</w:ins>'


def del_xml(text: str) -> str:
    """A tracked deletion."""
    return (
        f'<w:del w:id="902" w:author="Teacher" w:date="{_DATE}">'
        f'<w:r><w:delText xml:space="preserve">{escape(text)}</w:delText></w:r></w:del>'
    )


def move_from_xml(text: str) -> str:
    """The old place of a tracked move (Word shows it struck through)."""
    return (
        f'<w:moveFrom w:id="903" w:author="Teacher" w:date="{_DATE}">'
        f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:moveFrom>'
    )


def simple_field_xml(instr: str, *result_runs: str) -> str:
    return f"<w:fldSimple w:instr={quoteattr(instr)}>{''.join(result_runs)}</w:fldSimple>"


def field_xml(instr: str, *result_runs: str) -> str:
    """A complex field: its code (`w:instrText`) is never text; its result is."""
    return (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r><w:instrText xml:space="preserve">{escape(instr)}</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        + "".join(result_runs)
        + '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


def sdt_xml(*content: str) -> str:
    """A content control around run-level or block-level XML."""
    return (
        '<w:sdt><w:sdtPr><w:id w:val="904"/></w:sdtPr>'
        f"<w:sdtContent>{''.join(content)}</w:sdtContent></w:sdt>"
    )


def equation_xml(text: str = "x=1") -> str:
    """An Office Math equation (`m:oMath`)."""
    return f'<m:oMath><m:r><m:t xml:space="preserve">{escape(text)}</m:t></m:r></m:oMath>'


def textbox_xml(*paragraphs: str, fallback: bool = True, shape_id: int = 1) -> str:
    """A run holding a text box, as Word writes one: the DrawingML shape under `mc:Choice`
    and, with `fallback`, the same paragraphs again as VML under `mc:Fallback`."""
    body = "".join(paragraphs)
    choice = (
        '<mc:Choice Requires="wps"><w:drawing>'
        '<wp:anchor distT="0" distB="0" distL="114300" distR="114300" simplePos="0" '
        'relativeHeight="1" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        '<wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        '<wp:extent cx="1828800" cy="914400"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapSquare wrapText="bothSides"/><wp:docPr id="{900 + shape_id}" '
        f'name="Text Box {shape_id}"/><wp:cNvGraphicFramePr/>'
        '<a:graphic><a:graphicData '
        'uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">'
        '<wps:wsp><wps:cNvSpPr txBox="1"/><wps:spPr><a:xfrm><a:off x="0" y="0"/>'
        '<a:ext cx="1828800" cy="914400"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
        f"</a:prstGeom></wps:spPr><wps:txbx><w:txbxContent>{body}</w:txbxContent></wps:txbx>"
        "<wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:anchor></w:drawing></mc:Choice>"
    )
    fall = (
        f'<mc:Fallback><w:pict><v:shape id="TextBox{shape_id}" type="#_x0000_t202" '
        'style="width:144pt;height:72pt"><v:textbox>'
        f"<w:txbxContent>{body}</w:txbxContent></v:textbox></v:shape></w:pict></mc:Fallback>"
        if fallback
        else ""
    )
    return f"<w:r><mc:AlternateContent>{choice}{fall}</mc:AlternateContent></w:r>"


def vml_textbox_xml(*paragraphs: str, shape_id: int = 2) -> str:
    """A run holding an old-style VML text box (`w:pict`), with no `mc:AlternateContent`."""
    return (
        f'<w:r><w:pict><v:shape id="TextBox{shape_id}" type="#_x0000_t202" '
        'style="width:144pt;height:72pt"><v:textbox>'
        f"<w:txbxContent>{''.join(paragraphs)}</w:txbxContent></v:textbox></v:shape></w:pict></w:r>"
    )


def drawing_xml(rid: str, alt: str = "", shape_id: int = 1) -> str:
    """A run holding an inline DrawingML picture of the image related as `rid`."""
    ext = f'<a:ext cx="{EMU_PER_INCH}" cy="{EMU_PER_INCH}"/>'
    return (
        '<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{EMU_PER_INCH}" cy="{EMU_PER_INCH}"/>'
        f'<wp:docPr id="{shape_id}" name="Picture {shape_id}" descr={quoteattr(alt)}/>'
        '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="picture"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch>'
        f'</pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>{ext}</a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def object_xml(rid: str) -> str:
    """A run holding an embedded object (an old Equation Editor equation, say), shown through
    its VML preview picture (`v:imagedata`), which is usually a WMF or EMF."""
    return (
        '<w:r><w:object w:dxaOrig="1440" w:dyaOrig="720">'
        '<v:shape id="_x0000_i1025" type="#_x0000_t75" style="width:72pt;height:36pt" o:ole="">'
        f'<v:imagedata r:id="{rid}" o:title=""/></v:shape>'
        '<o:OLEObject Type="Embed" ProgID="Equation.3" ShapeID="_x0000_i1025" '
        'DrawAspect="Content" ObjectID="_1"/></w:object></w:r>'
    )


def tc_xml(
    *paragraphs: str, span: int = 1, vmerge: str | None = None, fill: str | None = None
) -> str:
    """One table cell. `span` writes `gridSpan`; `vmerge` is "restart" or "continue"; `fill`
    shades the cell (`tcPr/w:shd`). A cell with no paragraphs gets an empty one."""
    props = []
    if span > 1:
        props.append(f'<w:gridSpan w:val="{span}"/>')
    if vmerge == "restart":
        props.append('<w:vMerge w:val="restart"/>')
    elif vmerge == "continue":
        props.append("<w:vMerge/>")
    if fill:
        props.append(f'<w:shd w:val="clear" w:color="auto" w:fill={quoteattr(fill)}/>')
    tcpr = f"<w:tcPr>{''.join(props)}</w:tcPr>" if props else ""
    return f"<w:tc>{tcpr}{''.join(paragraphs) or '<w:p/>'}</w:tc>"


def tr_xml(*cells: str, deleted: bool = False) -> str:
    """One table row; `deleted` marks it as a tracked deletion."""
    trpr = (
        f'<w:trPr><w:del w:id="905" w:author="Teacher" w:date="{_DATE}"/></w:trPr>'
        if deleted
        else ""
    )
    return f"<w:tr>{trpr}{''.join(cells)}</w:tr>"


def tbl_xml(*rows: str, cols: int = 2) -> str:
    grid = "".join('<w:gridCol w:w="2000"/>' for _ in range(cols))
    return (
        '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr>'
        f"<w:tblGrid>{grid}</w:tblGrid>{''.join(rows)}</w:tbl>"
    )


def parse_fragment(xml: str) -> list:
    """Parse one or more elements of raw XML (the namespaces above are declared for you)."""
    root = parse_xml(f"<fragment {_NSDECLS}>{xml}</fragment>")
    return list(root)


# ---------------------------------------------------------------------------------------------
# Pictures and packages


def png_bytes(width: int = 4, height: int = 3, *, noise: bool = False) -> bytes:
    """A real PNG. With `noise` its pixels are random, so it hardly compresses (for size)."""
    if noise:
        import os

        img = Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))
    else:
        img = Image.new("RGB", (width, height), (200, 30, 30))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def image_bytes(fmt: str, width: int = 4, height: int = 3) -> bytes:
    """A small real image in a Pillow format: "PNG", "JPEG", "GIF", "TIFF", "BMP"."""
    out = io.BytesIO()
    Image.new("RGB", (width, height), (30, 120, 200)).save(out, fmt)
    return out.getvalue()


# An EMF needs only to not be a PNG, JPEG or GIF here: its header record, then " EMF".
EMF_BYTES = b"\x01\x00\x00\x00" + b"\x00" * 36 + b" EMF" + b"\x00" * 48
WMF_BYTES = b"\xd7\xcd\xc6\x9a" + b"\x00" * 40


def rezip(
    data: bytes, *, drop: tuple[str, ...] = (), replace: dict[str, bytes] | None = None
) -> bytes:
    """A copy of a zip (a .docx) without the `drop` members and with `replace`d contents."""
    replace = replace or {}
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as src,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst,
    ):
        for info in src.infolist():
            if info.filename in drop:
                continue
            dst.writestr(info.filename, replace.get(info.filename, src.read(info.filename)))
    return out.getvalue()


def without_numbering(data: bytes) -> bytes:
    """A copy of a .docx with no numbering part (and no relationship to one)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        rels = z.read("word/_rels/document.xml.rels")
    rels = re.sub(rb"<Relationship [^>]*/numbering\"[^>]*/>", b"", rels)
    return rezip(data, drop=("word/numbering.xml",), replace={"word/_rels/document.xml.rels": rels})


# ---------------------------------------------------------------------------------------------
# The builder


class DocxBuilder:
    """A Word document under construction. Each method appends to the end of the body."""

    def __init__(self) -> None:
        self.doc = Document()
        self._shape_id = 100

    # -- styles and numbering --

    def char_style(
        self,
        name: str,
        *,
        bold: bool | None = None,
        italic: bool | None = None,
        font: str | None = None,
        base: str | None = None,
    ) -> str:
        """Add a character style; returns its id (for `r_xml(style_id=...)`)."""
        style = self.doc.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)
        if base:
            style.base_style = self.doc.styles[base]
        style.font.bold = bold
        style.font.italic = italic
        if font:
            style.font.name = font
        return style.style_id

    def para_style(self, name: str, *, base: str | None = None, font: str | None = None) -> str:
        """Add a paragraph style; returns its id (for `p_xml(style_id=...)`)."""
        style = self.doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        if base:
            style.base_style = self.doc.styles[base]
        if font:
            style.font.name = font
        return style.style_id

    def numbering(self, *formats: str) -> int:
        """Add a list definition whose level n has `numFmt` formats[n] ("decimal", "bullet",
        "none", "lowerLetter", ...); returns its `numId`."""
        numbering = self.doc.part.numbering_part.element
        abstracts = numbering.iterchildren(qn("w:abstractNum"))
        abstract_ids = [int(a.get(qn("w:abstractNumId"))) for a in abstracts]
        num_ids = [int(n.get(qn("w:numId"))) for n in numbering.iterchildren(qn("w:num"))]
        abstract_id = max(abstract_ids, default=0) + 1
        num_id = max(num_ids, default=0) + 1
        levels = "".join(
            f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/>'
            f'<w:lvlText w:val="%{i + 1}."/></w:lvl>'
            for i, fmt in enumerate(formats)
        )
        (abstract,) = parse_fragment(
            f'<w:abstractNum w:abstractNumId="{abstract_id}">{levels}</w:abstractNum>'
        )
        (num,) = parse_fragment(
            f'<w:num w:numId="{num_id}"><w:abstractNumId w:val="{abstract_id}"/></w:num>'
        )
        first_num = numbering.find(qn("w:num"))
        if first_num is not None:
            first_num.addprevious(abstract)
        else:
            numbering.append(abstract)
        numbering.append(num)
        return num_id

    # -- content --

    def paragraph(self, *parts: Part, style: str | None = None) -> Paragraph:
        para = self.doc.add_paragraph(style=style)
        _fill(para, parts)
        return para

    def title(self, *parts: Part) -> Paragraph:
        return self.paragraph(*parts, style="Title")

    def heading(self, *parts: Part, level: int = 1) -> Paragraph:
        return self.paragraph(*parts, style=f"Heading {level}")

    def bullet(self, *parts: Part) -> Paragraph:
        """A "List Bullet" paragraph: its numbering is on the style, not the paragraph."""
        return self.paragraph(*parts, style="List Bullet")

    def numbered(self, *parts: Part) -> Paragraph:
        """A "List Number" paragraph: its numbering is on the style, not the paragraph."""
        return self.paragraph(*parts, style="List Number")

    def code(self, *lines: str | list[Part], font: str = "Consolas") -> list[Paragraph]:
        """One paragraph per line, each in a monospace font. A line may be a list of parts
        (`hl(..., font=...)` for an answer inside code)."""
        out = []
        for line in lines:
            parts = [mono(line, font=font)] if isinstance(line, str) else line
            out.append(self.paragraph(*parts))
        return out

    def table(self, rows: list[list[Part | list[Part]]]) -> Table:
        """A table of one paragraph per cell; a cell is one part or a list of parts."""
        ncols = max(len(r) for r in rows)
        table = self.doc.add_table(rows=len(rows), cols=ncols)
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                parts = cell if isinstance(cell, list) else [cell]
                _fill(table.cell(r, c).paragraphs[0], parts)
        return table

    def picture_run(
        self, data: bytes, alt: str = "", content_type: str | None = None, ext: str = ""
    ) -> Xml:
        """A run holding a picture of `data`, to put in a paragraph or a cell. Without a
        `content_type`, python-docx stores it (PNG, JPEG, GIF, BMP, TIFF); with one (say
        "image/x-emf", ext "emf"), the bytes go in as they are."""
        if content_type:
            rid = self.image_part(data, content_type, ext)
        else:
            rid, _ = self.doc.part.get_or_add_image(io.BytesIO(data))
        self._shape_id += 1
        return Xml(drawing_xml(rid, alt, self._shape_id))

    def picture(
        self, data: bytes, alt: str = "", content_type: str | None = None, ext: str = ""
    ) -> Paragraph:
        """A paragraph holding only a picture."""
        return self.paragraph(self.picture_run(data, alt, content_type, ext))

    def image_part(self, data: bytes, content_type: str, ext: str) -> str:
        """Store `data` as a media part of the given type; returns the relationship id."""
        package = self.doc.part.package
        partname: PackURI = package.next_partname(f"/word/media/image%d.{ext}")
        part = OpcPart(partname, content_type, data, package)
        return self.doc.part.relate_to(part, RT.IMAGE)

    def raw(self, xml: str) -> None:
        """Append raw body-level XML (`w:p`, `w:tbl`, `w:sdt`, ...) before the section settings."""
        body = self.doc.element.body
        sect = body.find(qn("w:sectPr"))
        for element in parse_fragment(xml):
            if sect is not None:
                sect.addprevious(element)
            else:
                body.append(element)

    def to_bytes(self) -> bytes:
        out = io.BytesIO()
        self.doc.save(out)
        return out.getvalue()


def _fill(para: Paragraph, parts) -> None:
    for part in parts:
        if isinstance(part, str):
            para.add_run(part)
        elif isinstance(part, Xml):
            for element in parse_fragment(part.xml):
                para._p.append(element)
        else:
            _add_run(para, part)


def _add_run(para: Paragraph, spec: Run) -> None:
    run = para.add_run(spec.text, style=spec.style)
    if spec.bold is not None:
        run.bold = spec.bold
    if spec.italic is not None:
        run.italic = spec.italic
    if spec.font:
        run.font.name = spec.font
    rpr = run._r.get_or_add_rPr()
    if spec.highlight:
        rpr.get_or_add_highlight().set(qn("w:val"), spec.highlight)
    if spec.fill:
        fill = quoteattr(spec.fill)
        (shd,) = parse_fragment(f'<w:shd w:val="clear" w:color="auto" w:fill={fill}/>')
        rpr.append(shd)


# ---------------------------------------------------------------------------------------------
# A realistic teacher's copy


def sample_handout() -> bytes:
    """A short teacher's copy with something of everything the reader handles: a title,
    two sections, highlighted answers (one with alternatives, one split across runs), a code
    listing with an answer in it, a bulleted and a numbered list, a table with an answer, and
    a picture. Six blanks."""
    doc = DocxBuilder()
    doc.title("Loops in Python")
    doc.paragraph("Work through this sheet as the slides go.")
    doc.heading("Counting loops")
    doc.paragraph("A ", hl("for"), " loop repeats a block a fixed number of times.")
    doc.paragraph("Each pass through the loop is called an ", hl("iteration / pass"), ".")
    doc.code("for i in range(3):", ["    ", hl("print", font="Consolas"), mono("(i)")])
    doc.bullet("range(3) gives ", hl("0, 1 and 2"))
    doc.heading("Condition loops")
    doc.paragraph(
        "A ", hl("while"), " loop repeats ", bold("as long as"), " its condition is true."
    )
    doc.numbered("Set up the counter.")
    doc.numbered("Test the condition.")
    doc.table(
        [["Loop", "Use it when"], ["for", ["you know ", hl("how many times", color="green")]]]
    )
    doc.picture(png_bytes(), alt="A flowchart of a loop")
    return doc.to_bytes()


def two_blanks(first: str = "for", second: str = "while") -> bytes:
    """A teacher's copy of two sections with one highlighted answer each: `first`, then
    `second`. Two blanks, in that reading order."""
    doc = DocxBuilder()
    doc.heading("Counting loops")
    doc.paragraph("A ", hl(first), " loop repeats a block a fixed number of times.")
    doc.heading("Condition loops")
    doc.paragraph("A ", hl(second), " loop repeats as long as its condition is true.")
    return doc.to_bytes()
