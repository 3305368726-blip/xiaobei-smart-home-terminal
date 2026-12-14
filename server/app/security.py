from __future__ import annotations

import hashlib
import hmac
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


def hash_token(token: str) -> str:
    """Return the stable digest stored by the gateway."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_device_token(expected_hash: str, supplied_token: str) -> bool:
    """Compare a supplied token with the expected SHA-256 digest."""
    supplied_hash = hash_token(supplied_token)
    return hmac.compare_digest(expected_hash.lower(), supplied_hash.lower())


@dataclass
class _DeviceUsage:
    minute_events: deque[datetime] = field(default_factory=deque)
    day: date | None = None
    day_count: int = 0


class RateLimiter:
    """Small in-memory limiter suitable for one personal device."""

    def __init__(self, *, per_minute: int, per_day: int) -> None:
        if per_minute < 1 or per_day < 1:
            raise ValueError("rate limits must be positive")
        self.per_minute = per_minute
        self.per_day = per_day
        self._usage: dict[str, _DeviceUsage] = defaultdict(_DeviceUsage)
        self._lock = threading.Lock()

    def allow(self, device_id: str, now: datetime) -> bool:
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")

        with self._lock:
            usage = self._usage[device_id]
            minute_cutoff = now - timedelta(minutes=1)
            while usage.minute_events and usage.minute_events[0] <= minute_cutoff:
                usage.minute_events.popleft()

            if usage.day != now.date():
                usage.day = now.date()
                usage.day_count = 0

            if len(usage.minute_events) >= self.per_minute:
                return False
            if usage.day_count >= self.per_day:
                return False

            usage.minute_events.append(now)
            usage.day_count += 1
            return True
