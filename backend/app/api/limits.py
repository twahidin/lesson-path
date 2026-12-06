"""A request-body cap that runs before routing and authentication."""
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_TOO_LARGE = {"detail": "That upload is too large."}


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Answers 413 to a body over `max_bytes`: at once from `Content-Length`, or mid-stream
    when the body is chunked and declares nothing. Pure ASGI, so the body is never buffered."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            try:
                too_big = int(declared) > self.max_bytes
            except ValueError:
                too_big = False  # not a number: the server's own parser refuses it
            if too_big:
                await JSONResponse(_TOO_LARGE, status_code=413)(scope, receive, send)
                return

        seen = 0
        responded = False  # we have sent a response of our own (or the app has begun one)
        refused = False

        async def counting_receive() -> Message:
            nonlocal seen, responded, refused
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.max_bytes and not refused:
                    refused = True
                    if not responded:
                        responded = True
                        await JSONResponse(_TOO_LARGE, status_code=413)(scope, receive, send)
                    raise _TooLarge
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal responded
            if refused:
                return  # the app is failing on our refusal: its own 500 must not follow the 413
            if message["type"] == "http.response.start":
                responded = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _TooLarge:
            pass
