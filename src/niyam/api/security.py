"""Access control and spend limits for the HTTP API.

Two things are protected:

- Routes that change the graph or spend model calls on stored work (amendments,
  citation reviews, obligation extraction). When `NIYAM_API_KEY` is set, they need
  that key in the `Authorization: Bearer` or `X-API-Key` header.
- `/ask`, which calls the answer model for every request. It stays open so the
  product can be tried, with a per-client rate limit and an optional daily cap, so
  a public deployment cannot run up an unbounded bill.

Without `NIYAM_API_KEY` the write routes are open. That is the local development
mode, and `/health` says so.
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

API_KEY_ENV = "NIYAM_API_KEY"
ASK_PER_MINUTE_ENV = "NIYAM_ASK_PER_MINUTE"
ASK_DAILY_LIMIT_ENV = "NIYAM_ASK_DAILY_LIMIT"

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# POST routes that only read and compute. They do not change stored state.
OPEN_POST_PATHS = frozenset({"/ask", "/answers/check", "/extract"})
DEFAULT_ASK_PER_MINUTE = 20


def configured_key() -> str:
    return os.environ.get(API_KEY_ENV, "").strip()


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


def _presented_key(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.headers.get("x-api-key", "").strip()


def _client(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class AskLimiter:
    """A sliding one-minute window per client and a counter per UTC day."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self._day = ""
        self._day_count = 0

    def check(self, client: str, now: float | None = None) -> str | None:
        """Return None when the request may proceed, else the reason it may not."""
        now = time.time() if now is None else now
        per_minute = _int_env(ASK_PER_MINUTE_ENV, DEFAULT_ASK_PER_MINUTE)
        daily = _int_env(ASK_DAILY_LIMIT_ENV, 0)
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        with self._lock:
            if day != self._day:
                self._day, self._day_count = day, 0
            if daily and self._day_count >= daily:
                return f"daily limit of {daily} questions reached; it resets at 00:00 UTC"
            window = self._recent[client]
            while window and now - window[0] >= 60:
                window.popleft()
            if per_minute and len(window) >= per_minute:
                return f"rate limit of {per_minute} questions a minute reached"
            window.append(now)
            self._day_count += 1
            if len(self._recent) > 10_000:  # forget idle clients
                for key in [k for k, v in self._recent.items() if not v]:
                    del self._recent[key]
        return None


class AccessControl(BaseHTTPMiddleware):
    def __init__(self, app, limiter: AskLimiter | None = None) -> None:
        super().__init__(app)
        self.limiter = limiter or AskLimiter()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path.rstrip("/") or "/"
        if request.method == "POST" and path == "/ask":
            reason = self.limiter.check(_client(request))
            if reason:
                return JSONResponse(status_code=429, content={"detail": reason})
        elif request.method not in SAFE_METHODS and path not in OPEN_POST_PATHS:
            key = configured_key()
            if key and not hmac.compare_digest(_presented_key(request), key):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "this route changes stored data and needs the API key"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        return await call_next(request)


def describe() -> dict:
    """What /health reports about access control."""
    return {
        "write_routes_protected": bool(configured_key()),
        "ask_per_minute": _int_env(ASK_PER_MINUTE_ENV, DEFAULT_ASK_PER_MINUTE),
        "ask_daily_limit": _int_env(ASK_DAILY_LIMIT_ENV, 0),
    }
