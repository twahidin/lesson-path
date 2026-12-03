"""CORS allowlist. The browser app is served from another origin than the API, so every
cross-origin call is preflighted; `authorization` must be named explicitly because the
wildcard does not cover it."""
from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from app.config import settings


def origins() -> list[str]:
    return [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]


def install(app: FastAPI) -> None:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins(),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["authorization", "content-type"],
        # a cross-origin fetch sees no other response header than the safelisted ones; the
        # download routes name their file here
        expose_headers=["Content-Disposition"],
        max_age=600,
    )
