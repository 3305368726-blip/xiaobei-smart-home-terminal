"""Archived campus-assistant WebSocket integration tests."""
from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.conversation import ConversationService
from app.knowledge import KnowledgeBase
from app.main import create_app
from app.security import hash_token

KNOWLEDGE_PATH = Path(__file__).parents[1] / "data" / "knowledge.json"
DEVICE_TOKEN = "test-device-token"
ADMIN_PASSWORD = "test-admin-password"
AUDIO_ONE_SECOND = b"\x00\x00" * 16000


class FakeASR:
    async def transcribe(self, wav: bytes) -> str:
        assert wav.startswith(b"RIFF")
        return "图书馆周末几点关门"


class FakeTTS:
    def __init__(self) -> None:
        self.texts: list[str] = []

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        self.texts.append(text)
        yield b"\x01\x00" * 2400
        yield b"\x02\x00" * 2400


class FakeChat:
    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, messages: list[dict[str, str]]) -> str:
        self.calls += 1
        return "周末图书馆8点开馆，22点闭馆。"


class FakeWeather:
    async def current_summary(self) -> str:
        return "无锡当前晴。"


@pytest.fixture
def app():
    chat = FakeChat()
    conversation = ConversationService(
        chat=chat,
        weather=FakeWeather(),
        knowledge=KnowledgeBase.from_file(KNOWLEDGE_PATH),
    )
    settings = Settings(
        device_id="xiaobei-01",
        device_token_hash=hash_token(DEVICE_TOKEN),
        deepseek_api_key="unused-in-tests",
        admin_token_hash=hash_token(ADMIN_PASSWORD),
    )
    return create_app(
        settings=settings,
        asr=FakeASR(),
        conversation=conversation,
        tts=FakeTTS(),
    )


def connect(client: TestClient, token: str = DEVICE_TOKEN):
    return client.websocket_connect(
        "/v1/device/session",
        headers={"Authorization": f"Bearer {token}"},
    )


def hello(ws) -> None:
    ws.send_json(
        {
            "type": "hello",
            "protocol": 1,
            "device_id": "xiaobei-01",
            "fw_version": "0.1.0",
        }
    )
    assert ws.receive_json()["type"] == "ready"
    assert ws.receive_json()["state"] == "idle"


def test_health_endpoints(app) -> None:
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json() == {"status": "ready"}


def test_reject_missing_bearer_token(app) -> None:
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/device/session") as ws,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        ws.receive_json()
    assert exc.value.code == 4401


def test_full_voice_turn_event_order(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "utterance_start", "turn_id": "turn-1"})
        assert ws.receive_json()["state"] == "recording"
        ws.send_bytes(AUDIO_ONE_SECOND)
        ws.send_json({"type": "utterance_end", "turn_id": "turn-1", "duration_ms": 1000})

        assert ws.receive_json()["state"] == "thinking"
        assert ws.receive_json() == {
            "type": "asr_final",
            "turn_id": "turn-1",
            "text": "图书馆周末几点关门",
        }
        assert ws.receive_json()["type"] == "response_text"
        assert ws.receive_json()["state"] == "speaking"
        audio_start = ws.receive_json()
        assert audio_start["type"] == "audio_start"
        assert audio_start["sample_rate"] == 24000
        assert audio_start["format"] == "s16le"
        first = ws.receive_bytes()
        second = ws.receive_bytes()
        assert first == b"\x01\x00" * 2400
        assert second == b"\x02\x00" * 2400
        assert ws.receive_json() == {"type": "audio_end", "turn_id": "turn-1"}
        assert ws.receive_json()["state"] == "idle"


def test_boot_greeting_streams_audio_without_a_voice_turn(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "greeting_request"})

        assert ws.receive_json()["state"] == "speaking"
        audio_start = ws.receive_json()
        assert audio_start == {
            "type": "audio_start",
            "turn_id": "boot-greeting",
            "sample_rate": 24000,
            "channels": 1,
            "format": "s16le",
        }
        assert ws.receive_bytes() == b"\x01\x00" * 2400
        assert ws.receive_bytes() == b"\x02\x00" * 2400
        assert ws.receive_json() == {"type": "audio_end", "turn_id": "boot-greeting"}
        assert ws.receive_json()["state"] == "idle"
        assert app.state.tts.texts == ["很高兴见到你"]


def test_boot_greeting_is_only_played_once_per_connection(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "greeting_request"})
        assert ws.receive_json()["state"] == "speaking"
        assert ws.receive_json()["type"] == "audio_start"
        ws.receive_bytes()
        ws.receive_bytes()
        assert ws.receive_json()["type"] == "audio_end"
        assert ws.receive_json()["state"] == "idle"

        ws.send_json({"type": "greeting_request"})
        event = ws.receive_json()
        assert event["type"] == "error"
        assert event["code"] == "greeting_already_played"


@pytest.mark.parametrize("duration_ms", [499, 15001])
def test_reject_audio_outside_duration_bounds(app, duration_ms: int) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "utterance_start", "turn_id": "turn-bad"})
        ws.receive_json()
        ws.send_bytes(AUDIO_ONE_SECOND)
        ws.send_json({"type": "utterance_end", "turn_id": "turn-bad", "duration_ms": duration_ms})
        event = ws.receive_json()
        assert event["type"] == "error"
        assert event["code"] == "invalid_duration"
        assert ws.receive_json()["state"] == "idle"


def test_unknown_event_returns_protocol_error(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "unknown"})
        event = ws.receive_json()
        assert event["type"] == "error"
        assert event["code"] == "protocol_error"
        assert event["recoverable"] is True


def test_cancel_turn_clears_context_and_returns_idle(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "utterance_start", "turn_id": "turn-cancel"})
        assert ws.receive_json()["state"] == "recording"
        ws.send_bytes(AUDIO_ONE_SECOND)
        ws.send_json({"type": "utterance_cancel", "turn_id": "turn-cancel"})
        assert ws.receive_json() == {"type": "conversation_cleared"}
        assert ws.receive_json()["state"] == "idle"


def test_second_start_event_is_rejected_without_losing_active_turn(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "utterance_start", "turn_id": "turn-one"})
        assert ws.receive_json()["state"] == "recording"
        ws.send_json({"type": "utterance_start", "turn_id": "turn-two"})
        assert ws.receive_json()["code"] == "turn_busy"
        ws.send_bytes(AUDIO_ONE_SECOND)
        ws.send_json({"type": "utterance_end", "turn_id": "turn-one", "duration_ms": 1000})
        assert ws.receive_json()["state"] == "thinking"
        assert ws.receive_json()["type"] == "asr_final"
        assert ws.receive_json()["type"] == "response_text"
        assert ws.receive_json()["state"] == "speaking"
        assert ws.receive_json()["type"] == "audio_start"
        ws.receive_bytes()
        ws.receive_bytes()
        assert ws.receive_json()["type"] == "audio_end"
        assert ws.receive_json()["state"] == "idle"


def test_mothership_login_status_and_remote_command(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        assert client.get("/v1/mothership/status").status_code == 401

        login = client.post(
            "/mothership/login",
            json={"password": ADMIN_PASSWORD},
        )
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]

        status = client.get("/v1/mothership/status")
        assert status.status_code == 200
        assert status.json()["online"] is True
        assert status.json()["left"] == "unknown"

        command = client.post(
            "/v1/mothership/command",
            json={"action": "open"},
            headers={"X-CSRF-Token": csrf},
        )
        assert command.status_code == 202
        command_id = command.json()["command_id"]
        event = ws.receive_json()
        assert event == {
            "type": "mothership_command",
            "command_id": command_id,
            "action": "open",
        }

        ws.send_json(
            {
                "type": "mothership_state",
                "left": "open",
                "right": "open",
                "emergency": False,
                "fault": None,
                "espnow_online": False,
                "mission": "idle",
                "drone_state": "unknown",
            }
        )
        ws.send_json({"type": "clear_conversation"})
        ws.receive_json()
        ws.receive_json()

        updated = client.get("/v1/mothership/status").json()
        assert updated["left"] == "open"
        assert updated["right"] == "open"

        rejected = client.post(
            "/v1/mothership/command",
            json={"action": "open"},
            headers={"X-CSRF-Token": csrf},
        )
        assert rejected.status_code == 409


def test_mothership_command_requires_csrf(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        login = client.post("/mothership/login", json={"password": ADMIN_PASSWORD})
        assert login.status_code == 200
        response = client.post("/v1/mothership/command", json={"action": "open"})
        assert response.status_code == 403


def test_mothership_rejects_unknown_password(app) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/mothership/login",
            json={"password": "wrong-password"},
        )
        assert response.status_code == 401
