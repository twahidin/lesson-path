import re

from app.main import app


def _cors():
    return next(m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware")


def test_cors_allow_headers_names_authorization():
    mw = _cors()
    assert "authorization" in mw.kwargs["allow_headers"]
    assert mw.kwargs["allow_origins"] == ["http://localhost:5173"]


def test_cors_methods_and_max_age_are_the_documented_ones():
    kw = _cors().kwargs
    assert kw["allow_methods"] == ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    assert kw["allow_headers"] == ["authorization", "content-type"]
    assert kw["max_age"] == 600


def test_content_disposition_is_exposed_so_a_download_can_read_its_filename():
    # Without this a cross-origin fetch cannot see the header and the zip is saved under a fallback.
    assert _cors().kwargs["expose_headers"] == ["Content-Disposition"]


def test_allowed_origins_are_split_on_commas_and_trimmed(monkeypatch):
    from fastapi import FastAPI

    from app.api import cors
    from app.config import settings

    monkeypatch.setattr(settings, "allowed_origins", "https://a.example, https://b.example ,")
    probe = FastAPI()
    cors.install(probe)
    mw = next(m for m in probe.user_middleware if m.cls.__name__ == "CORSMiddleware")
    assert mw.kwargs["allow_origins"] == ["https://a.example", "https://b.example"]


def test_every_response_carries_a_process_time_in_milliseconds(client):
    r = client.get("/api/health")
    assert re.fullmatch(r"\d+\.\d", r.headers["x-process-time"]), r.headers
    r404 = client.get("/api/nope")
    assert r404.status_code == 404 and "x-process-time" in r404.headers


def test_a_preflight_from_an_allowed_origin_is_answered(client):
    r = client.options(
        "/api/teacher/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    # Starlette adds the CORS-safelisted names to the list; the two we name must be in it.
    allowed = {h.strip().lower() for h in r.headers["access-control-allow-headers"].split(",")}
    assert {"authorization", "content-type"} <= allowed


def test_a_preflight_from_another_origin_is_refused(client):
    r = client.options(
        "/api/teacher/me",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers


def test_a_cross_origin_response_exposes_content_disposition(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert r.headers["access-control-expose-headers"] == "Content-Disposition"


# ---- compression ------------------------------------------------------------------------------
# GZip sits inside CORS and the timer, so both still stamp a compressed response.


def test_the_middleware_order_is_timer_then_cors_then_body_limit_then_gzip():
    # user_middleware lists the outermost first
    assert [m.cls.__name__ for m in app.user_middleware] == [
        "ProcessTimeMiddleware", "CORSMiddleware", "BodyLimitMiddleware", "GZipMiddleware",
    ]
    gz = app.user_middleware[3]
    assert gz.kwargs["minimum_size"] == 1024
