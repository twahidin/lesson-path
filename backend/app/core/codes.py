"""Six-character join codes.

The alphabet drops the look-alikes 0, O, 1 and I, so a code read aloud or
copied from a projector is hard to get wrong.
"""

import secrets

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6


def new_join_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def normalise(raw: str) -> str:
    """Upper-case and drop anything outside the alphabet (spaces, dashes, look-alikes)."""
    return "".join(ch for ch in raw.upper() if ch in ALPHABET)
