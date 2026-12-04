"""Turn pasted text or an Excel-saved CSV into roster lines. Pure: no database."""

import csv
import io
from dataclasses import dataclass, field

from app.core import names


@dataclass(frozen=True)
class RosterLine:
    name: str
    student_ref: str = ""
    line: int = field(default=0, compare=False)  # line in the teacher's text; 0 when unknown


class RosterError(Exception):
    """The roster cannot be added. `problems` are readable lines the teacher can act on."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def parse(text: str) -> list[RosterLine]:
    """One student per line: the first cell is the name, the second (if any) a student ref.
    A tab anywhere in the text means tab-separated, else commas. Blank lines are skipped, and so is a first line whose first cell is exactly `Name` (any
    case). Raises RosterError listing every problem by line number."""
    text = text.lstrip("\ufeff")
    # A paste straight from Excel is tab-separated; a saved file is comma-separated.
    delimiter = "\t" if "\t" in text else ","
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    lines: list[RosterLine] = []
    problems: list[str] = []
    seen: dict[str, tuple[int, str]] = {}
    first = True
    for row in rows:
        cells = [c.strip() for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            continue
        lineno = rows.line_num
        was_first, first = first, False
        if was_first and names.clean(cells[0]).casefold() == "name":
            continue
        name = names.clean(cells[0])
        if not name:
            problems.append(f"Line {lineno}: a name is required")
            continue
        if len(name) > names.MAX_NAME:
            problems.append(f"Line {lineno}: a name is at most {names.MAX_NAME} characters")
            continue
        k = names.key(name)
        if k in seen:
            problems.append(f"Line {lineno}: {seen[k][1]} is already on line {seen[k][0]}")
            continue
        seen[k] = (lineno, name)
        lines.append(RosterLine(name, cells[1] if len(cells) > 1 else "", lineno))
    if not problems and not lines:
        problems.append("No names found")
    if problems:
        raise RosterError(problems)
    return lines
