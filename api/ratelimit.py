"""MVP rate limit for the public demo: in-memory, per client IP, sliding window.

Enough for one free Render instance. Not shared across instances, reset on restart.
Note: the Streamlit UI calls the API from its own server, so all UI visitors share one
key. For the demo that works as a global cap on model spend.

Turn off with KH_RATE_LIMIT=off (the test suite does this).
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

# (path prefix, max requests, window seconds). First match wins; most specific first.
RULES: list[tuple[str, int, int]] = [
    ("/scenario/run", 3, 600),     # one run with runs=3 is many model calls
    ("/eval/full", 3, 600),
    ("/search", 30, 60),           # model-calling paths
    ("/ingest", 30, 60),
    ("/gaps/propose", 30, 60),
    ("/scenario/steps", 30, 60),
    ("/eval", 30, 60),
    ("/drift/check", 30, 60),
    ("/", 300, 60),                # everything else
]

_hits: dict[tuple[str, str], deque] = defaultdict(deque)
_lock = threading.Lock()


def enabled() -> bool:
    return os.environ.get("KH_RATE_LIMIT", "on").lower() not in ("off", "0", "false")


def _client(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rule(path: str) -> tuple[str, int, int]:
    return next(r for r in RULES if path.startswith(r[0]))


def check(client: str, path: str, now: float | None = None) -> int | None:
    """Record a hit. Returns seconds to wait if over the limit, else None."""
    prefix, limit, window = _rule(path)
    now = time.monotonic() if now is None else now
    with _lock:
        q = _hits[(client, prefix)]
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return int(q[0] + window - now) + 1
        q.append(now)
    return None


def reset() -> None:
    with _lock:
        _hits.clear()


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if enabled() and request.url.path != "/health":
            wait = check(_client(request), request.url.path)
            if wait is not None:
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": str(wait)},
                    content={"detail": f"Demo rate limit reached. Try again in {wait} seconds."},
                )
        return await call_next(request)
