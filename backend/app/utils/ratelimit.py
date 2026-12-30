"""Small in-memory rate limiter.

shortcut: counters live in one process, move them to Redis before running
more than one worker or instance.
"""
import threading
import time
from typing import Dict, List, Tuple

from fastapi import HTTPException, Request, status

from app.config import settings

_MAX_KEYS = 10_000
_limiters: List["RateLimiter"] = []


def client_ip(request: Request) -> str:
    """The caller's address, from the header our own proxy sets if there is one.

    X-Forwarded-For is never used: a caller can send any value in it.
    """
    if settings.CLIENT_IP_HEADER:
        value = request.headers.get(settings.CLIENT_IP_HEADER)
        if value:
            return value.strip()
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """At most `limit` hits per key in each `window` seconds."""

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self._hits: Dict[str, Tuple[float, int]] = {}   # key → (window start, count)
        self._lock = threading.Lock()
        _limiters.append(self)

    def check(self, key: str) -> None:
        """Raise 429 if the key has used up its limit. Does not count a hit."""
        with self._lock:
            start, count = self._hits.get(key, (0.0, 0))
        remaining = start + self.window - time.monotonic()
        if count >= self.limit and remaining > 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Please wait a while and try again.",
                headers={"Retry-After": str(int(remaining) + 1)},
            )

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) >= _MAX_KEYS:
                self._hits = {k: v for k, v in self._hits.items() if v[0] + self.window > now}
                while len(self._hits) >= _MAX_KEYS:
                    self._hits.pop(next(iter(self._hits)))
            start, count = self._hits.get(key, (now, 0))
            self._hits[key] = (now, 1) if start + self.window <= now else (start, count + 1)

    def by_ip(self, request: Request) -> None:
        """Use as a FastAPI dependency."""
        key = client_ip(request)
        self.check(key)
        self.hit(key)


def reset_all() -> None:
    """Clear every counter (tests)."""
    for limiter in _limiters:
        limiter._hits.clear()


api_limit    = RateLimiter(300, 60)         # any API call, per IP
login_limit  = RateLimiter(20, 60)          # login attempts, per IP
signup_limit = RateLimiter(10, 3600)        # new accounts, per IP
failed_login = RateLimiter(20, 900)         # wrong passwords, per email (from any IP)
upload_limit = RateLimiter(30, 600)         # Excel uploads, per IP
report_limit = RateLimiter(60, 600)         # PDF reports, per IP
