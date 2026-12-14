"""Archived mothership manager and administration sessions."""
from __future__ import annotations

import asyncio
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import WebSocket

from app.protocol import ClientEvent
from app.security import hash_token

DOOR_STATES = {"unknown", "closed", "opening", "open", "closing", "fault"}
ACTIVE_MISSIONS = {
    "takeoff_request",
    "opening",
    "ready",
    "armed",
    "landing",
    "closing",
}


class MothershipError(Exception):
    status_code = 400
    code = "mothership_error"


class DeviceOffline(MothershipError):
    status_code = 409
    code = "device_offline"


class MothershipBusy(MothershipError):
    status_code = 409
    code = "mothership_busy"


@dataclass
class MothershipSnapshot:
    online: bool = False
    left: str = "unknown"
    right: str = "unknown"
    emergency: bool = False
    fault: str | None = None
    espnow_online: bool = False
    mission: str = "idle"
    drone_state: str = "unknown"
    drone_id: str | None = None
    command_id: str | None = None
    command_accepted: bool | None = None
    command_reason: str | None = None
    last_seen: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "online": self.online,
            "left": self.left,
            "right": self.right,
            "emergency": self.emergency,
            "fault": self.fault,
            "espnow_online": self.espnow_online,
            "mission": self.mission,
            "drone_state": self.drone_state,
            "drone_id": self.drone_id,
            "command_id": self.command_id,
            "command_accepted": self.command_accepted,
            "command_reason": self.command_reason,
            "last_seen": self.last_seen.isoformat() if self.last_seen else None,
        }


class MothershipManager:
    def __init__(self) -> None:
        self._socket: WebSocket | None = None
        self._send_lock = asyncio.Lock()
        self._state = MothershipSnapshot()

    async def attach(self, websocket: WebSocket) -> None:
        async with self._send_lock:
            self._socket = websocket
            self._state.online = True
            self._state.last_seen = datetime.now(UTC)

    async def detach(self, websocket: WebSocket) -> None:
        async with self._send_lock:
            if self._socket is websocket:
                self._socket = None
                self._state.online = False
                self._state.espnow_online = False

    def status(self) -> dict[str, Any]:
        return self._state.as_dict()

    async def handle_device_event(self, event: ClientEvent, now: datetime) -> None:
        if event.type == "mothership_state":
            self._update_state(event.payload, now)
            return
        if event.type == "mothership_ack":
            self._state.command_id = _optional_string(event.payload.get("command_id"))
            self._state.command_accepted = _optional_bool(event.payload.get("accepted"))
            self._state.command_reason = _optional_string(event.payload.get("reason"))
            self._state.last_seen = now

    async def send_command(self, action: str) -> str:
        if action not in {"open", "close"}:
            raise MothershipError("action must be open or close")
        if self._socket is None:
            raise DeviceOffline("mothership device is offline")
        if self._state.mission in ACTIVE_MISSIONS:
            raise MothershipBusy("an ESP-NOW takeoff/landing mission is active")
        if action == "open" and self._state.left == "open" and self._state.right == "open":
            raise MothershipBusy("both doors are already open")
        if action == "close" and self._state.left == "closed" and self._state.right == "closed":
            raise MothershipBusy("both doors are already closed")

        command_id = f"cmd-{uuid.uuid4().hex[:12]}"
        async with self._send_lock:
            if self._socket is None:
                raise DeviceOffline("mothership device is offline")
            await self._socket.send_json(
                {
                    "type": "mothership_command",
                    "command_id": command_id,
                    "action": action,
                }
            )
            self._state.command_id = command_id
            self._state.command_accepted = None
            self._state.command_reason = None
        return command_id

    def _update_state(self, payload: dict[str, Any], now: datetime) -> None:
        left = _door_state(payload.get("left"))
        right = _door_state(payload.get("right"))
        if left is not None:
            self._state.left = left
        if right is not None:
            self._state.right = right
        self._state.emergency = bool(payload.get("emergency", self._state.emergency))
        self._state.espnow_online = bool(
            payload.get("espnow_online", self._state.espnow_online)
        )
        self._state.mission = (
            str(payload.get("mission", self._state.mission))[:32] or "unknown"
        )
        self._state.drone_state = str(
            payload.get("drone_state", self._state.drone_state)
        )[:32]
        if "drone_id" in payload:
            self._state.drone_id = _optional_string(payload.get("drone_id"))
        if "fault" in payload:
            self._state.fault = _optional_string(payload.get("fault"))
        self._state.last_seen = now


@dataclass(frozen=True)
class AdminSession:
    csrf_token: str
    expires_at: datetime


class AdminSessions:
    def __init__(
        self,
        token_hash: str,
        *,
        ttl_hours: int = 8,
        max_sessions: int = 8,
    ) -> None:
        self._token_hash = token_hash
        self._ttl = timedelta(hours=ttl_hours)
        self._max_sessions = max_sessions
        self._sessions: dict[str, AdminSession] = {}

    @property
    def enabled(self) -> bool:
        return bool(self._token_hash)

    def login(self, password: str, now: datetime | None = None) -> tuple[str, AdminSession]:
        if not self.enabled or not hmac.compare_digest(
            hash_token(password), self._token_hash
        ):
            raise PermissionError("invalid administrator credentials")
        current = now or datetime.now(UTC)
        self._prune(current)
        if len(self._sessions) >= self._max_sessions:
            oldest = min(self._sessions, key=lambda key: self._sessions[key].expires_at)
            self._sessions.pop(oldest, None)
        session_id = secrets.token_urlsafe(32)
        session = AdminSession(
            csrf_token=secrets.token_urlsafe(24),
            expires_at=current + self._ttl,
        )
        self._sessions[session_id] = session
        return session_id, session

    def authenticate(
        self, session_id: str | None, now: datetime | None = None
    ) -> AdminSession | None:
        if not session_id:
            return None
        current = now or datetime.now(UTC)
        self._prune(current)
        return self._sessions.get(session_id)

    def logout(self, session_id: str | None) -> None:
        if session_id:
            self._sessions.pop(session_id, None)

    def _prune(self, now: datetime) -> None:
        expired = [
            key for key, session in self._sessions.items() if session.expires_at <= now
        ]
        for key in expired:
            self._sessions.pop(key, None)


def _door_state(value: Any) -> str | None:
    if isinstance(value, str) and value in DOOR_STATES:
        return value
    return None


def _optional_string(value: Any) -> str | None:
    return str(value)[:120] if value is not None else None


def _optional_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None
