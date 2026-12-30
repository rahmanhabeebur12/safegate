"""DEPLOY_MODE=public: what the hosted demo needs on top of local mode.

Everything here is off in local mode. In public mode, every request must use the
real domain and the demo login before it can reach the rest of the app.
"""
import base64
import binascii
import hmac
import os

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

HEALTH = "/healthz"
OFF = ("/api/mcp", "/api/external-tasks")  # outside agents
SECRETS = {"DEMO_PASSWORD": 16, "ADMIN_PASSWORD": 16, "AUDIT_SECRET": 32}  # shortest length accepted


def on() -> bool:
    mode = os.environ.get("DEPLOY_MODE", "").strip().lower()
    if mode not in ("", "local", "public"):  # a typing mistake must not open the site
        raise RuntimeError("DEPLOY_MODE must be local or public")
    return mode == "public"


def host() -> str:
    """The real domain. Render sets RENDER_EXTERNAL_HOSTNAME by itself."""
    return (os.environ.get("PUBLIC_HOST", "").strip() or os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()).lower()


def check_settings() -> None:
    """Refuse to start if anything is missing. Values are never in the message."""
    problems = [f"{name} needs at least {length} characters" for name, length in SECRETS.items()
                if len(os.environ.get(name, "").strip()) < length]
    user = os.environ.get("DEMO_USER", "").strip()
    if not user or ":" in user:
        problems.append("DEMO_USER is missing or has a colon in it")
    if not host():
        problems.append("PUBLIC_HOST is missing")
    if not problems and len({os.environ[name].strip() for name in SECRETS}) < len(SECRETS):
        problems.append("the passwords and the audit secret must all be different")
    if problems:
        raise RuntimeError("SafeGate did not start in public mode: " + "; ".join(problems))


def _signed_in(header: str) -> bool:
    scheme, _, encoded = header.partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        given = base64.b64decode(encoded.strip(), validate=True)
    except (binascii.Error, ValueError):
        return False
    expected = f"{os.environ['DEMO_USER'].strip()}:{os.environ['DEMO_PASSWORD'].strip()}"
    return hmac.compare_digest(given, expected.encode())


class Gate:
    """The outermost layer. Only the health check gets past it without the login."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return None  # SafeGate has no WebSockets
        refusal = self._refuse(Request(scope))
        if refusal is None:
            return await self.app(scope, receive, self._secure(send))
        await refusal(scope, receive, self._secure(send))

    @staticmethod
    def _refuse(request: Request):
        if request.url.path == HEALTH:
            return PlainTextResponse("ok")
        if request.headers.get("host", "").lower() != host():
            return PlainTextResponse("Unknown host", 400)
        if not _signed_in(request.headers.get("authorization", "")):
            return PlainTextResponse("Sign in to see the SafeGate demo", 401,
                                     {"WWW-Authenticate": 'Basic realm="SafeGate demo", charset="UTF-8"'})
        if request.method not in ("GET", "HEAD") and request.headers.get("origin", "").lower() != f"https://{host()}":
            return JSONResponse({"detail": "Requests must come from the SafeGate page"}, 403)
        if request.url.path.startswith(OFF):
            return JSONResponse({"detail": "Outside agents are off in the public demo"}, 404)
        return None

    @staticmethod
    def _secure(send):
        async def wrapped(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"strict-transport-security", b"max-age=31536000"),
                                      (b"x-robots-tag", b"noindex")]
            await send(message)
        return wrapped
