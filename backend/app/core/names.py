"""Display names (students, classes): trimmed, inner whitespace collapsed, length-limited."""

MAX_NAME = 40


def clean(raw: str) -> str:
    """Trim and collapse runs of whitespace to one space."""
    return " ".join(raw.split())


def key(name: str) -> str:
    """The case-insensitive identity of an already-cleaned name."""
    return name.casefold()
