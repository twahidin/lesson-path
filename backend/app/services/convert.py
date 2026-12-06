"""PowerPoint to slide images. Pure conversion: no database, no files service.

The real converter runs LibreOffice (pptx to pdf) then poppler's pdftoppm (pdf to PNGs) as
subprocesses; a background job calls it, so it may take a while. The fake draws plain
placeholder slides so tests and demos need neither tool."""
import io
import logging
import os
import signal
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation

from app.config import settings
from app.core.errors import UserFacingError

log = logging.getLogger(__name__)

SLIDE_WIDTH = 1920
THUMB_WIDTH = 320


@dataclass(frozen=True)
class ConvertedSlide:
    png: bytes
    thumb: bytes
    notes: str


class ConvertError(UserFacingError):
    """A conversion failure whose message is fit to show the teacher."""


Converter = Callable[[Path, Path], list[ConvertedSlide]]


def _run(args: list[str], timeout: int) -> None:
    """The one place a subprocess starts. Tests replace it.

    The child gets its own session, so a timeout kills the whole process group: LibreOffice
    starts helper processes (`oosplash`, `soffice.bin`) that a plain kill would orphan."""
    proc = subprocess.Popen(
        args, start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.communicate()
        raise
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, args, stdout, stderr)


def _step(args: list[str]) -> None:
    try:
        _run(args, settings.convert_timeout_seconds)
    except subprocess.TimeoutExpired as e:
        log.warning("%s timed out after %s s", args[0], e.timeout)
        raise ConvertError(
            "The conversion took too long. Try a smaller file, or split the deck."
        ) from e
    except FileNotFoundError as e:
        raise ConvertError(
            f"The slide converter is not set up on this server ({args[0]} was not found)."
        ) from e
    except subprocess.CalledProcessError as e:
        stderr = e.stderr
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        log.warning("%s failed (exit %s): %s", args[0], e.returncode, (stderr or "")[-2000:])
        raise ConvertError(
            "The slides couldn't be converted. Check the file opens in PowerPoint."
        ) from e


def _visible_notes(path: Path) -> list[str]:
    """Notes of each visible (not hidden) slide, in order."""
    try:
        prs = Presentation(str(path))
        notes = []
        for slide in prs.slides:
            if slide._element.get("show") == "0":
                continue
            text = slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ""
            notes.append(text.rstrip())
        return notes
    except Exception as e:  # noqa: BLE001 - python-pptx raises many types for a bad file
        raise ConvertError("That file isn't a PowerPoint deck") from e


def make_thumbnail(png: bytes) -> bytes:
    """A PNG `THUMB_WIDTH` wide, aspect kept."""
    with Image.open(io.BytesIO(png)) as img:
        height = max(1, round(img.height * THUMB_WIDTH / img.width))
        out = io.BytesIO()
        img.convert("RGB").resize((THUMB_WIDTH, height), Image.Resampling.LANCZOS).save(out, "PNG")
        return out.getvalue()


def _page_number(p: Path) -> int:
    return int(p.stem.rsplit("-", 1)[1])


def convert_pptx(path: Path, workdir: Path) -> list[ConvertedSlide]:
    notes = _visible_notes(path)
    workdir = Path(workdir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    profile = f"{workdir.as_uri()}/profile"  # a fresh profile per conversion: no shared lock
    _step([
        settings.soffice_path, "--headless", f"-env:UserInstallation={profile}",
        "--convert-to", "pdf", "--outdir", str(workdir), str(path),
    ])
    pdf = workdir / f"{Path(path).stem}.pdf"
    _step([
        settings.pdftoppm_path, "-png", "-scale-to-x", str(SLIDE_WIDTH), "-scale-to-y", "-1",
        str(pdf), str(workdir / "p"),
    ])
    # pdftoppm pads page numbers by page count (p-1, p-01, ...): sort on the integer
    pages = sorted(workdir.glob("p-*.png"), key=_page_number)
    if len(pages) != len(notes):
        raise ConvertError(
            "The slides and their notes did not line up "
            f"({len(pages)} pages for {len(notes)} slides). Try saving the deck again."
        )
    slides = []
    for page, note in zip(pages, notes, strict=True):
        png = page.read_bytes()
        slides.append(ConvertedSlide(png=png, thumb=make_thumbnail(png), notes=note))
    return slides


def fake_converter(path: Path, workdir: Path) -> list[ConvertedSlide]:
    slides = []
    for n, note in enumerate(_visible_notes(path), start=1):
        img = Image.new("RGB", (SLIDE_WIDTH, 1080), "white")
        try:
            font = ImageFont.load_default(size=160)
        except TypeError:  # Pillow older than 10.1 has a fixed-size default font
            font = ImageFont.load_default()
        ImageDraw.Draw(img).text((SLIDE_WIDTH // 2, 540), f"Slide {n}", fill="black",
                                 font=font, anchor="mm")
        buf = io.BytesIO()
        img.save(buf, "PNG")
        png = buf.getvalue()
        slides.append(ConvertedSlide(png=png, thumb=make_thumbnail(png), notes=note))
    return slides


_override: Converter | None = None


def set_converter(fn: Converter | None) -> None:
    global _override
    _override = fn


def current() -> Converter:
    if _override is not None:
        return _override
    return fake_converter if settings.fake_converter else convert_pptx


def kind() -> Literal["libreoffice", "fake"]:
    return "fake" if settings.fake_converter else "libreoffice"
