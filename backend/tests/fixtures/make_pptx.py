"""Build small .pptx decks for tests."""
from pathlib import Path

from pptx import Presentation

_TITLE_ONLY = 5


def build(path: Path, slides: list[tuple[str, str]], hidden: set[int] | None = None) -> None:
    """Write a deck of (title, notes) slides to `path`; `hidden` holds 1-based indices to hide."""
    hidden = hidden or set()
    prs = Presentation()
    for n, (title, notes) in enumerate(slides, start=1):
        slide = prs.slides.add_slide(prs.slide_layouts[_TITLE_ONLY])
        slide.shapes.title.text = title
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        if n in hidden:
            slide._element.set("show", "0")
    prs.save(str(path))
