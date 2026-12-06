"""Checking a student's answer: how two answers are compared."""

import pytest

from app.services.answers import normalise


@pytest.mark.parametrize(
    ("value", "match_case", "expected"),
    [
        ("  Print(“hi”) ", False, 'print("hi")'),
        ("  Print(“hi”) ", True, 'Print("hi")'),
        ("a   b", False, "a b"),
        ("it’s ‘x’ ‚y‛ 5′", False, "it's 'x' 'y' 5'"),
        ("„a‟ 6″", False, '"a" 6"'),
        ("a b c　d\t\ne", False, "a b c d e"),
        ("Café", True, "Café"),  # NFC: e + combining acute is é
        ("STRASSE", False, "strasse"),
        ("Straße", False, "strasse"),  # casefold, not lower
    ],
)
def test_normalise(value, match_case, expected):
    assert normalise(value, match_case) == expected
