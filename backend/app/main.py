import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import orjson
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import db
from app.api import cors
from app.api import files as files_api
from app.api import interactives as interactives_api
from app.api.limits import BodyLimitMiddleware
from app.api import signin
from app.api import student as student_api
from app.api.teacher import accounts as teacher_accounts
from app.api.teacher import auth as teacher_auth
from app.api.teacher import backup as teacher_backup
from app.api.teacher import classes as teacher_classes
from app.api.teacher import handouts as teacher_handouts
from app.api.teacher import lessons as teacher_lessons
from app.api.teacher import runs as teacher_runs
from app.config import settings
from app.core.errors import Blocked
from app.services import convert, decks, jobs, teachers


def _log_app_info_to_stderr() -> None:
    """Send the `app` loggers' INFO to stderr. Uvicorn configures only its own loggers, so
    without this the root logger has no handler and Python's last-resort handler (WARNING and
    up) drops every INFO line. Idempotent; the root logger is left alone."""
    logger = logging.getLogger("app")
    if logger.handlers:
        return
    handler = logging.StreamHandler()  # stderr, where uvicorn writes its own lines
    handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


_log_app_info_to_stderr()
log = logging.getLogger(__name__)


def _seed_admin() -> None:
    """Create the admin from TLP_ADMIN_USERNAME / TLP_ADMIN_PASSWORD, or bring its password and
    flag up to date. No password means no admin (a warning, since nothing can then sign in on a
    fresh database); a bad value warns and the server still starts, so one typo in a variable
    cannot take the whole school down."""
    username, password = settings.admin_username.strip(), settings.admin_password
    if not password:
        log.warning("TLP_ADMIN_PASSWORD is not set: no admin account is seeded")
        return
    try:
        outcome = teachers.ensure(username, password, is_admin=True)
    except ValueError as e:
        log.warning("admin account not seeded: %s (TLP_ADMIN_USERNAME / TLP_ADMIN_PASSWORD)", e)
        return
    log.info("admin account %r %s", username, outcome)


class ORJSONResponse(JSONResponse):
    """orjson-backed JSON. FastAPI's own `ORJSONResponse` is deprecated and warns on
    every use, which the suite's `filterwarnings = error` turns into a failure."""

    def render(self, content: Any) -> bytes:
        return orjson.dumps(content, option=orjson.OPT_NON_STR_KEYS)


class ProcessTimeMiddleware:
    """Pure ASGI: stamp `X-Process-Time: <ms>` (one decimal) on every response, so the number
    a load script reads is server time, not network time."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()

        async def send_with_time(message: Message) -> None:
            if message["type"] == "http.response.start":
                ms = (time.perf_counter() - started) * 1000
                message.setdefault("headers", []).append(
                    (b"x-process-time", f"{ms:.1f}".encode())
                )
            await send(message)

        await self.app(scope, receive, send_with_time)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    conn = db.connect()
    try:
        db.migrate(conn)
    finally:
        conn.close()
    _seed_admin()
    jobs.fail_orphans()  # a restart killed every pool thread
    decks.fail_orphans()  # ...and left their decks saying `converting`
    yield


app = FastAPI(default_response_class=ORJSONResponse, lifespan=lifespan)


@app.exception_handler(Blocked)
async def _blocked(_: Request, exc: Blocked) -> JSONResponse:
    """Any `Blocked` raised under a route is a 409 carrying its readable reason."""
    return ORJSONResponse(status_code=409, content={"detail": exc.reason})


# Starlette wraps in reverse: the last added is outermost. GZip goes first, so it is innermost:
# CORS and the timer still stamp a compressed response. Responses under 1 KB (most polls) are
# sent as they are.
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_mb * 1024 * 1024)
cors.install(app)
app.add_middleware(ProcessTimeMiddleware)   # added last, so outermost: it times preflights too

app.include_router(signin.router)
app.include_router(files_api.router)
app.include_router(interactives_api.router)
app.include_router(teacher_auth.router)
app.include_router(teacher_accounts.router)
app.include_router(teacher_backup.router)
app.include_router(teacher_classes.router)
app.include_router(teacher_lessons.router)
app.include_router(teacher_handouts.router)
app.include_router(teacher_runs.router)
app.include_router(student_api.router)


@app.get("/api/health")
def health() -> dict[str, Any]:
    conn = db.connect()
    try:
        schema = db.schema_version(conn)
    finally:
        conn.close()
    return {"ok": True, "schema": schema, "converter": convert.kind()}
