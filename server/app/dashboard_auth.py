from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    if not password:
        raise ValueError("password must not be empty")
    salt_value = salt or os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_value,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return "$".join(
        [
            "scrypt",
            str(_SCRYPT_N),
            str(_SCRYPT_R),
            str(_SCRYPT_P),
            _encode_bytes(salt_value),
            _encode_bytes(digest),
        ]
    )


def verify_password(password: str, encoded: str) -> bool:
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = _decode_bytes(parts[4])
        expected = _decode_bytes(parts[5])
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
        )
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(actual, expected)


class SessionSigner:
    def __init__(self, secret: str, *, ttl_seconds: int = 43200) -> None:
        if not secret:
            raise ValueError("session secret is required")
        if ttl_seconds < 60:
            raise ValueError("session ttl must be at least 60 seconds")
        self._secret = secret.encode("utf-8")
        self.ttl_seconds = ttl_seconds

    def issue(self, now: datetime) -> str:
        current = _ensure_aware(now)
        payload = {
            "sub": "admin",
            "iat": int(current.timestamp()),
            "exp": int((current + timedelta(seconds=self.ttl_seconds)).timestamp()),
        }
        encoded = _encode_bytes(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        signature = self._sign(encoded)
        return f"{encoded}.{signature}"

    def verify(self, token: str, now: datetime) -> bool:
        if not token or "." not in token:
            return False
        encoded, supplied_signature = token.split(".", maxsplit=1)
        expected_signature = self._sign(encoded)
        if not hmac.compare_digest(supplied_signature, expected_signature):
            return False
        try:
            payload = json.loads(_decode_bytes(encoded))
        except (ValueError, json.JSONDecodeError):
            return False
        if not isinstance(payload, dict) or payload.get("sub") != "admin":
            return False
        exp = payload.get("exp")
        iat = payload.get("iat")
        if isinstance(exp, bool) or not isinstance(exp, int):
            return False
        if isinstance(iat, bool) or not isinstance(iat, int):
            return False
        current = int(_ensure_aware(now).timestamp())
        if iat > current + 60:
            return False
        return current < exp

    def _sign(self, value: str) -> str:
        digest = hmac.new(self._secret, value.encode("ascii"), hashlib.sha256).digest()
        return _encode_bytes(digest)


class LoginLimiter:
    def __init__(self, *, max_attempts: int = 5, window_seconds: int = 300) -> None:
        if max_attempts < 1 or window_seconds < 1:
            raise ValueError("login limiter values must be positive")
        self.max_attempts = max_attempts
        self.window = timedelta(seconds=window_seconds)
        self._attempts: dict[str, deque[datetime]] = defaultdict(deque)

    def allow(self, key: str, now: datetime) -> bool:
        current = _ensure_aware(now)
        attempts = self._attempts[key]
        cutoff = current - self.window
        while attempts and attempts[0] <= cutoff:
            attempts.popleft()
        return len(attempts) < self.max_attempts

    def record_failure(self, key: str, now: datetime) -> None:
        self._attempts[key].append(_ensure_aware(now))

    def record_success(self, key: str) -> None:
        self._attempts.pop(key, None)


class DashboardAuth:
    cookie_name = "xiaobei_session"

    def __init__(
        self,
        *,
        password_hash: str = "",
        session_secret: str = "",
        ttl_seconds: int = 43200,
        cookie_secure: bool = True,
    ) -> None:
        self.password_hash = password_hash
        self.signer = (
            SessionSigner(session_secret, ttl_seconds=ttl_seconds)
            if session_secret
            else None
        )
        self.cookie_secure = cookie_secure
        self.ttl_seconds = ttl_seconds
        self.limiter = LoginLimiter()

    @property
    def configured(self) -> bool:
        return bool(self.password_hash and self.signer is not None)

    def verify_password(self, password: str) -> bool:
        if not self.configured:
            return False
        return verify_password(password, self.password_hash)

    def issue_session(self, now: datetime) -> str | None:
        if self.signer is None:
            return None
        return self.signer.issue(now)

    def verify_session(self, token: str, now: datetime) -> bool:
        if self.signer is None:
            return False
        return self.signer.verify(token, now)


def _ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("time must be timezone-aware")
    return value.astimezone(UTC)


def _encode_bytes(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_bytes(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] != "hash":
        print("usage: python -m app.dashboard_auth hash", file=sys.stderr)
        return 2
    password = sys.stdin.readline().rstrip("\r\n")
    if not password:
        print("password must not be empty", file=sys.stderr)
        return 2
    print(hash_password(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
