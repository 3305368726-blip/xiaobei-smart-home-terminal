from datetime import UTC, datetime, timedelta

from app.security import RateLimiter, hash_token, verify_device_token


def test_verify_device_token_accepts_matching_token() -> None:
    token = "device-secret"

    assert verify_device_token(hash_token(token), token) is True


def test_verify_device_token_rejects_wrong_token() -> None:
    assert verify_device_token(hash_token("device-secret"), "wrong-secret") is False


def test_rate_limiter_allows_five_turns_per_minute() -> None:
    limiter = RateLimiter(per_minute=5, per_day=120)
    now = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

    for second in range(5):
        assert limiter.allow("xiaobei-01", now + timedelta(seconds=second)) is True

    assert limiter.allow("xiaobei-01", now + timedelta(seconds=5)) is False
    assert limiter.allow("xiaobei-01", now + timedelta(seconds=61)) is True


def test_rate_limiter_enforces_daily_limit_independently() -> None:
    limiter = RateLimiter(per_minute=200, per_day=2)
    now = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

    assert limiter.allow("xiaobei-01", now) is True
    assert limiter.allow("xiaobei-01", now + timedelta(minutes=2)) is True
    assert limiter.allow("xiaobei-01", now + timedelta(minutes=4)) is False
