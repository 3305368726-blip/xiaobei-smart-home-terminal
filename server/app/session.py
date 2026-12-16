from __future__ import annotations

import io
import wave
from dataclasses import dataclass, field
from datetime import datetime, timedelta


def pcm_to_wav(pcm: bytes, *, sample_rate: int = 16000) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return output.getvalue()


@dataclass
class _ConversationState:
    history: list[dict[str, str]] = field(default_factory=list)
    last_appliance_id: str | None = None
    last_active: datetime | None = None


class SessionStore:
    def __init__(self, *, idle_seconds: int = 1800) -> None:
        self.idle_seconds = idle_seconds
        self._states: dict[str, _ConversationState] = {}

    def history(self, device_id: str, now: datetime) -> list[dict[str, str]]:
        self._expire(now)
        state = self._states.setdefault(device_id, _ConversationState())
        state.last_active = now
        return list(state.history)

    def last_appliance(self, device_id: str, now: datetime) -> str | None:
        self._expire(now)
        state = self._states.get(device_id)
        if state is None:
            return None
        state.last_active = now
        return state.last_appliance_id

    def update(
        self,
        device_id: str,
        history: list[dict[str, str]],
        now: datetime,
        *,
        last_appliance_id: str | None = None,
    ) -> None:
        self._states[device_id] = _ConversationState(
            history=list(history)[-12:],
            last_appliance_id=last_appliance_id,
            last_active=now,
        )

    def clear(self, device_id: str) -> None:
        self._states.pop(device_id, None)

    def _expire(self, now: datetime) -> None:
        cutoff = now - timedelta(seconds=self.idle_seconds)
        stale = [
            device_id
            for device_id, state in self._states.items()
            if state.last_active is not None and state.last_active < cutoff
        ]
        for device_id in stale:
            self._states.pop(device_id, None)


@dataclass
class _FailureState:
    count: int = 0
    cooldown_until: datetime | None = None


class FailureGate:
    def __init__(self, *, failure_threshold: int = 3, cooldown_seconds: int = 30) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._states: dict[str, _FailureState] = {}

    def allow(self, device_id: str, now: datetime) -> bool:
        state = self._states.get(device_id)
        if state is None or state.cooldown_until is None:
            return True
        if now >= state.cooldown_until:
            self._states.pop(device_id, None)
            return True
        return False

    def record_failure(self, device_id: str, now: datetime) -> None:
        state = self._states.setdefault(device_id, _FailureState())
        state.count += 1
        if state.count >= self.failure_threshold:
            state.cooldown_until = now + timedelta(seconds=self.cooldown_seconds)

    def record_success(self, device_id: str) -> None:
        self._states.pop(device_id, None)


@dataclass
class ActiveTurn:
    turn_id: str
    chunks: list[bytes] = field(default_factory=list)
    byte_count: int = 0

    def append(self, chunk: bytes, *, max_bytes: int) -> None:
        next_size = self.byte_count + len(chunk)
        if next_size > max_bytes:
            raise ValueError("audio_too_large")
        self.chunks.append(chunk)
        self.byte_count = next_size

    @property
    def pcm(self) -> bytes:
        return b"".join(self.chunks)
