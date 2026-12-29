"""Who may act as admin: one password from .env, a login limit, and sessions.

Sessions and failed attempts are kept in memory, so a restart signs everyone
out. Nothing here is logged. Only hashes of session tokens are kept.
"""
import hashlib
import hmac
import secrets
import threading
import time

from app import config

COOKIE = "safegate_admin"
SESSION_SECONDS = 60 * 60
MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60

_lock = threading.Lock()
_sessions: dict[str, tuple[str, float]] = {}  # token hash: (CSRF token, end time)
_failures: list[float] = []


class Denied(Exception):
    """The message is safe to show."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def clear() -> None:
    with _lock:
        _sessions.clear()
        _failures.clear()


def _require_enabled() -> str:
    if not (password := config.admin_password()):
        raise Denied(503, "The admin board is disabled. Set ADMIN_PASSWORD in .env and restart SafeGate")
    return password


def login(password: str) -> tuple[str, str]:
    """Returns the session token and its CSRF token."""
    expected = _require_enabled()
    with _lock:
        now = time.monotonic()
        _failures[:] = [t for t in _failures if now - t < LOCK_SECONDS]
        # Everyone is on this computer, so the limit is shared, not per address.
        if len(_failures) >= MAX_FAILURES:
            raise Denied(429, f"Too many wrong passwords. Try again in {int((LOCK_SECONDS - now + _failures[0]) // 60) + 1} minutes")
        if not hmac.compare_digest(_hash(password), _hash(expected)):
            _failures.append(now)
            raise Denied(401, "Wrong password")
        _failures.clear()
        for key in [k for k, (_, end) in _sessions.items() if end <= now]:
            del _sessions[key]
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        _sessions[_hash(token)] = (csrf, now + SESSION_SECONDS)
        return token, csrf


def session(token: str) -> str:
    """The session's CSRF token. Raises if nobody is signed in."""
    _require_enabled()
    with _lock:
        csrf, end = _sessions.get(_hash(token), ("", 0.0))
        if not token or end <= time.monotonic():
            raise Denied(401, "Sign in as admin first")
        return csrf


def check_action(token: str, csrf: str) -> None:
    """Every admin action needs the session cookie and its CSRF token."""
    if not hmac.compare_digest(session(token).encode(), csrf.encode()):
        raise Denied(403, "This request did not come from the admin board")


def logout(token: str) -> None:
    with _lock:
        _sessions.pop(_hash(token), None)
