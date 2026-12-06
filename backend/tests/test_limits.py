from app.config import settings

CAP = settings.max_body_mb * 1024 * 1024
URL = "/api/teacher/lessons/1/deck"


def test_body_over_the_cap_is_refused_before_the_route(client):
    # unauthenticated: a 401 would mean the route ran first
    r = client.put(URL, headers={"Content-Length": str(CAP + 1)}, content=b"x")
    assert r.status_code == 413
    assert r.json() == {"detail": "That upload is too large."}


def test_streamed_body_over_the_cap_is_refused(client):
    def body():
        for _ in range(CAP // (1024 * 1024) + 2):
            yield b"x" * (1024 * 1024)

    r = client.put(
        URL, content=body(), headers={"content-type": "multipart/form-data; boundary=x"}
    )
    assert r.status_code == 413


def test_body_under_the_cap_passes(client):
    r = client.put(URL, content=b"x" * 1024)
    assert r.status_code == 401  # reached the route, which wants a token


def test_413_carries_cors_headers(client):
    origin = settings.allowed_origins.split(",")[0].strip()
    r = client.put(
        URL, headers={"Content-Length": str(CAP + 1), "Origin": origin}, content=b"x"
    )
    assert r.status_code == 413
    assert r.headers["access-control-allow-origin"] == origin
