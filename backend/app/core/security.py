"""Session tokens and password hashing.

Tokens are minted here and only their SHA-256 hex digest is ever stored, so a
leaked database does not leak live sessions. Passwords use bcrypt.
"""

import hashlib
import secrets

import bcrypt

# Read at call time so tests can monkeypatch it down to 4.
BCRYPT_ROUNDS = 12


def new_token() -> str:
    """43-character URL-safe base64 of 32 random bytes."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(pw: str) -> str:
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    return bcrypt.hashpw(pw.encode(), salt).decode()


def verify_password(pw: str, hashed: str) -> bool:
    return bcrypt.checkpw(pw.encode(), hashed.encode())
