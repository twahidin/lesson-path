import io
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from app.config import settings
from app.core.errors import UserFacingError
from app.services import convert
from app.services.convert import ConvertError
from fixtures import make_pptx


def _png(w: int = 1920, h: int = 1080) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


def _deck(tmp_path: Path, n: int = 3, hidden: set[int] | None = None) -> Path:
    path = tmp_path / f"deck{len(list(tmp_path.glob('*.pptx')))}.pptx"
    make_pptx.build(path, [(f"T{i}", f"note {i}") for i in range(1, n + 1)], hidden=hidden)
    return path


def _fake_pdf(args: list[str], pages: int = 3, names=None) -> None:
    """Stand in for soffice (creates <outdir>/<stem>.pdf) and pdftoppm (creates the PNGs)."""
    if "--convert-to" in args:
        outdir = Path(args[args.index("--outdir") + 1])
        assert Path(args[-1]).exists()
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / (Path(args[-1]).stem + ".pdf")).write_bytes(b"%PDF-fake")
    else:
        assert Path(args[-2]).exists(), "pdftoppm was not handed the PDF soffice wrote"
        prefix = Path(args[-1])
        width = len(str(pages))
        for n in range(1, pages + 1):
            label = names(n) if names else str(n).zfill(width)
            Path(f"{prefix}-{label}.png").write_bytes(_png())


def test_notes_stay_with_their_slide_when_one_is_hidden(tmp_path):
    src = tmp_path / "d.pptx"
    make_pptx.build(src, [("A", "note A"), ("B", "note B"), ("C", "note C")], hidden={2})
    out = convert.fake_converter(src, tmp_path / "w")
    assert [s.notes for s in out] == ["note A", "note C"]


def test_fake_converter_draws_1920_wide_slides_and_320_thumbs(tmp_path):
    out = convert.fake_converter(_deck(tmp_path, 2), tmp_path / "w")
    assert len(out) == 2
    assert Image.open(io.BytesIO(out[0].png)).size == (1920, 1080)
    assert Image.open(io.BytesIO(out[0].thumb)).size == (320, 180)


def test_each_conversion_gets_its_own_libreoffice_profile(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(convert, "_run", lambda args, timeout: calls.append(args) or _fake_pdf(args))
    convert.convert_pptx(_deck(tmp_path), tmp_path / "w1")
    convert.convert_pptx(_deck(tmp_path), tmp_path / "w2")
    profiles = [a for c in calls for a in c if a.startswith("-env:UserInstallation=")]
    assert len(profiles) == 2 and profiles[0] != profiles[1]


def test_profile_url_is_a_valid_file_uri_for_a_path_with_spaces(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(convert, "_run", lambda args, timeout: calls.append(args) or _fake_pdf(args))
    convert.convert_pptx(_deck(tmp_path), tmp_path / "my work & files")
    (profile,) = [a for a in calls[0] if a.startswith("-env:UserInstallation=")]
    assert profile.endswith("/my%20work%20%26%20files/profile")
    assert profile.startswith("-env:UserInstallation=file:///")


def test_pages_are_collected_in_numeric_order_and_paired_with_visible_notes(tmp_path, monkeypatch):
    # 12 visible slides: pdftoppm writes p-01 ... p-12, which sorts lexically the same, but
    # an unpadded p-1 ... p-12 would not; check both against the numeric order.
    for names in (None, lambda n: str(n)):
        monkeypatch.setattr(
            convert, "_run", lambda args, timeout, names=names: _fake_pdf(args, 12, names)
        )
        out = convert.convert_pptx(_deck(tmp_path, 12), tmp_path / f"w{bool(names)}")
        assert [s.notes for s in out] == [f"note {i}" for i in range(1, 13)]


def test_page_order_follows_the_page_number_not_the_file_name(tmp_path, monkeypatch):
    def run(args, timeout):
        if "--convert-to" in args:
            _fake_pdf(args)
            return
        assert Path(args[-2]).exists()
        prefix = Path(args[-1])
        for n in range(1, 11):
            h = 1000 + n
            Path(f"{prefix}-{n}.png").write_bytes(_png(1920, h))

    monkeypatch.setattr(convert, "_run", run)
    out = convert.convert_pptx(_deck(tmp_path, 10), tmp_path / "w")
    heights = [Image.open(io.BytesIO(s.png)).size[1] for s in out]
    assert heights == [1000 + n for n in range(1, 11)]


def test_hidden_slides_are_skipped_in_the_real_path(tmp_path, monkeypatch):
    monkeypatch.setattr(convert, "_run", lambda args, timeout: _fake_pdf(args, 2))
    out = convert.convert_pptx(_deck(tmp_path, 3, hidden={2}), tmp_path / "w")
    assert [s.notes for s in out] == ["note 1", "note 3"]


def test_the_tools_get_the_right_arguments(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(convert, "_run", lambda args, timeout: calls.append(args) or _fake_pdf(args))
    src = _deck(tmp_path)
    work = tmp_path / "w"
    convert.convert_pptx(src, work)
    soffice, pdftoppm = calls
    assert soffice[0] == settings.soffice_path
    assert "--headless" in soffice
    assert soffice[soffice.index("--convert-to") + 1] == "pdf"
    assert soffice[soffice.index("--outdir") + 1] == str(work.resolve())
    assert soffice[-1] == str(src)
    assert pdftoppm[:6] == [settings.pdftoppm_path, "-png", "-scale-to-x", "1920",
                            "-scale-to-y", "-1"]
    assert pdftoppm[6] == str(work.resolve() / f"{src.stem}.pdf")
    assert pdftoppm[7] == str(work.resolve() / "p")


def test_a_stem_with_a_space_and_a_dot_finds_its_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(convert, "_run", lambda args, timeout: _fake_pdf(args))
    src = tmp_path / "My Lesson v1.2.pptx"
    make_pptx.build(src, [("A", "a"), ("B", "b"), ("C", "c")])
    assert len(convert.convert_pptx(src, tmp_path / "w")) == 3


def test_tool_stderr_is_logged_but_not_shown_to_the_teacher(tmp_path, monkeypatch, caplog):
    def fail(args, timeout):
        raise subprocess.CalledProcessError(1, args, stderr=b"boom \xff")

    monkeypatch.setattr(convert, "_run", fail)
    with caplog.at_level("WARNING", logger="app.services.convert"):
        with pytest.raises(ConvertError) as ei:
            convert.convert_pptx(_deck(tmp_path), tmp_path / "w")
    assert ei.value.message == "The slides couldn't be converted. Check the file opens in PowerPoint."
    assert any(r.levelname == "WARNING" and "boom" in r.getMessage() for r in caplog.records)


def test_a_failure_with_no_stderr_still_logs(tmp_path, monkeypatch, caplog):
    def fail(args, timeout):
        raise subprocess.CalledProcessError(2, args)

    monkeypatch.setattr(convert, "_run", fail)
    with caplog.at_level("WARNING", logger="app.services.convert"):
        with pytest.raises(ConvertError):
            convert.convert_pptx(_deck(tmp_path), tmp_path / "w")
    assert any("exit 2" in r.getMessage() for r in caplog.records)


def test_hung_conversion_fails_readably(tmp_path, monkeypatch):
    def hang(args, timeout):
        raise subprocess.TimeoutExpired(args, timeout)

    monkeypatch.setattr(convert, "_run", hang)
    with pytest.raises(ConvertError, match="took too long"):
        convert.convert_pptx(_deck(tmp_path), tmp_path / "w")


def test_a_failing_tool_fails_readably(tmp_path, monkeypatch):
    def fail(args, timeout):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(convert, "_run", fail)
    with pytest.raises(ConvertError, match="couldn't be converted"):
        convert.convert_pptx(_deck(tmp_path), tmp_path / "w")


def test_a_missing_tool_is_a_convert_error_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "soffice_path", "definitely-not-installed-soffice")
    with pytest.raises(ConvertError, match="definitely-not-installed-soffice"):
        convert.convert_pptx(_deck(tmp_path), tmp_path / "w")


def test_convert_error_reaches_the_teacher():
    assert issubclass(ConvertError, UserFacingError)
    assert ConvertError("x").message == "x"


def test_page_count_mismatch_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(convert, "_run", lambda args, timeout: _fake_pdf(args, 2))
    with pytest.raises(ConvertError, match="^The slides and their notes did not line up"):
        convert.convert_pptx(_deck(tmp_path, 3), tmp_path / "w")


def test_not_a_pptx_is_an_error(tmp_path):
    bad = tmp_path / "x.pptx"
    bad.write_bytes(b"PK\x03\x04 this is a renamed docx, not a deck")
    with pytest.raises(ConvertError, match="That file isn't a PowerPoint deck"):
        convert.convert_pptx(bad, tmp_path / "w")
    with pytest.raises(ConvertError, match="That file isn't a PowerPoint deck"):
        convert.fake_converter(bad, tmp_path / "w")


def test_thumbnail_is_320_wide():
    thumb = convert.make_thumbnail(_png(1920, 1080))
    img = Image.open(io.BytesIO(thumb))
    assert img.format == "PNG" and img.size == (320, 180)


def test_current_follows_the_fake_setting(monkeypatch):
    monkeypatch.setattr(settings, "fake_converter", True)
    assert convert.current() is convert.fake_converter and convert.kind() == "fake"
    monkeypatch.setattr(settings, "fake_converter", False)
    assert convert.current() is convert.convert_pptx and convert.kind() == "libreoffice"


def test_set_converter_overrides_and_none_restores(monkeypatch):
    def mine(path, workdir):
        return []

    convert.set_converter(mine)
    try:
        assert convert.current() is mine
    finally:
        convert.set_converter(None)
    assert convert.current() is not mine


@pytest.mark.skipif(
    shutil.which(settings.soffice_path) is None or shutil.which(settings.pdftoppm_path) is None,
    reason="LibreOffice and pdftoppm are not both installed",
)
def test_real_libreoffice_converts_three_slides(tmp_path):
    src = tmp_path / "d.pptx"
    make_pptx.build(src, [("A", "note A"), ("B", "note B"), ("C", "note C")], hidden={2})
    out = convert.convert_pptx(src, tmp_path / "w")
    assert [s.notes for s in out] == ["note A", "note C"]
    assert Image.open(io.BytesIO(out[0].png)).width == 1920
    assert Image.open(io.BytesIO(out[0].thumb)).width == 320


def _alive(pid: int) -> bool:
    """Running, not merely a zombie: in a container nothing reaps an orphan, and a killed one
    stays listed as `Z` (it still answers `kill(pid, 0)`)."""
    import os

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except OSError:  # no /proc (macOS): the signal probe above is all there is
        return True
    return state != "Z"


def test_timeout_kills_the_whole_process_group(tmp_path):
    import os
    import time

    pidfile = tmp_path / "pid"
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        convert._run(["sh", "-c", f"sleep 60 & echo $! > {pidfile}; wait"], timeout=1)
    # a plain kill of the shell leaves the grandchild holding the pipes, so this call would block
    assert time.monotonic() - started < 10
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if not _alive(pid):
            return
        time.sleep(0.05)
    os.kill(pid, 9)  # do not leak it if the assertion fails
    pytest.fail("the grandchild survived the timeout")


def test_failure_keeps_stderr():
    with pytest.raises(subprocess.CalledProcessError) as e:
        convert._run(["sh", "-c", "echo oops >&2; exit 3"], 5)
    assert e.value.returncode == 3
    assert b"oops" in e.value.stderr
