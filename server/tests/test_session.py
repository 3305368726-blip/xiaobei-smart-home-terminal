from datetime import UTC, datetime, timedelta

from app.session import FailureGate


def test_failure_gate_cools_down_after_three_failures() -> None:
    gate = FailureGate(failure_threshold=3, cooldown_seconds=30)
    now = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

    gate.record_failure("xiaobei-01", now)
    gate.record_failure("xiaobei-01", now + timedelta(seconds=1))
    assert gate.allow("xiaobei-01", now + timedelta(seconds=2)) is True

    gate.record_failure("xiaobei-01", now + timedelta(seconds=2))
    assert gate.allow("xiaobei-01", now + timedelta(seconds=3)) is False
    assert gate.allow("xiaobei-01", now + timedelta(seconds=33)) is True


def test_success_resets_failure_count() -> None:
    gate = FailureGate(failure_threshold=3, cooldown_seconds=30)
    now = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)

    gate.record_failure("xiaobei-01", now)
    gate.record_failure("xiaobei-01", now)
    gate.record_success("xiaobei-01")
    gate.record_failure("xiaobei-01", now)

    assert gate.allow("xiaobei-01", now) is True
