from app.core import security


def test_tokens_are_long_random_and_hash_stably():
    a, b = security.new_token(), security.new_token()
    assert a != b and len(a) >= 43
    assert security.hash_token(a) == security.hash_token(a) != security.hash_token(b)
    assert security.hash_token(a) != a


def test_token_hash_is_sha256_hex():
    import hashlib

    token = security.new_token()
    assert security.hash_token(token) == hashlib.sha256(token.encode()).hexdigest()


def test_password_roundtrip(monkeypatch):
    monkeypatch.setattr(security, "BCRYPT_ROUNDS", 4)
    h = security.hash_password("hunter2")
    assert h.startswith("$2b$04$")  # the patched cost factor is what was used
    assert security.verify_password("hunter2", h)
    assert not security.verify_password("hunter3", h)
