from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.conversation import ConversationService
from app.devices import DeviceRegistry
from app.main import create_app
from app.security import hash_token
from app.telemetry import TelemetryStore

AUDIO_ONE_SECOND = b"\x00\x00" * 16000
LIVING_TOKEN = "living-token"
BEDROOM_TOKEN = "bedroom-token"


class FakeASR:
    async def transcribe(self, wav: bytes) -> str:
        assert wav.startswith(b"RIFF")
        return "你好"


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
        return "你好，我在。"


class FakeWeather:
    async def current_summary(self) -> str:
        return "无锡当前晴。"


def registry() -> DeviceRegistry:
    return DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token(LIVING_TOKEN),
            },
            {
                "device_id": "bedroom-01",
                "room": "卧室",
                "voice_token_hash": hash_token(BEDROOM_TOKEN),
            },
        ],
    )


@pytest.fixture
def app():
    devices = registry()
    telemetry = TelemetryStore(registry=devices, stale_seconds=15)
    conversation = ConversationService(
        chat=FakeChat(),
        weather=FakeWeather(),
        telemetry=telemetry,
        registry=devices,
    )
    settings = Settings(
        device_id="living-room-01",
        device_token_hash=hash_token(LIVING_TOKEN),
        deepseek_api_key="unused-in-tests",
        home_id="home-01",
        mqtt_enabled=False,
    )
    return create_app(
        settings=settings,
        asr=FakeASR(),
        conversation=conversation,
        tts=FakeTTS(),
        device_registry=devices,
        telemetry_store=telemetry,
    )


def connect(client: TestClient, token: str = LIVING_TOKEN):
    return client.websocket_connect(
        "/v1/device/session",
        headers={"Authorization": f"Bearer {token}"},
    )


def hello(ws, device_id: str = "living-room-01") -> None:
    ws.send_json(
        {
            "type": "hello",
            "protocol": 1,
            "device_id": device_id,
            "fw_version": "0.7.1",
        }
    )
    assert ws.receive_json()["type"] == "ready"
    assert ws.receive_json()["state"] == "idle"


def test_health_endpoints(app) -> None:
    with TestClient(app) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json() == {"status": "ready"}


def test_registry_home_must_match_settings() -> None:
    devices = registry()
    settings = Settings(
        device_id="living-room-01",
        device_token_hash=hash_token(LIVING_TOKEN),
        deepseek_api_key="unused-in-tests",
        home_id="different-home",
        mqtt_enabled=False,
    )
    mismatched = create_app(
        settings=settings,
        asr=FakeASR(),
        conversation=ConversationService(
            chat=FakeChat(),
            weather=FakeWeather(),
            telemetry=TelemetryStore(registry=devices),
            registry=devices,
        ),
        tts=FakeTTS(),
        device_registry=devices,
        telemetry_store=TelemetryStore(registry=devices),
    )

    with pytest.raises(ValueError, match="home_id"), TestClient(mismatched):
        pass


def test_reject_missing_bearer_token(app) -> None:
    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/device/session") as ws,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        ws.receive_json()
    assert exc.value.code == 4401


def test_reject_unknown_device_token(app) -> None:
    with (
        TestClient(app) as client,
        connect(client, token="wrong-token") as ws,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        ws.receive_json()
    assert exc.value.code == 4401


def test_second_registered_device_can_connect(app) -> None:
    with TestClient(app) as client, connect(client, token=BEDROOM_TOKEN) as ws:
        hello(ws, device_id="bedroom-01")


def test_hello_device_must_match_authenticated_token(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        ws.send_json(
            {
                "type": "hello",
                "protocol": 1,
                "device_id": "bedroom-01",
                "fw_version": "0.7.1",
            }
        )
        event = ws.receive_json()
        assert event["type"] == "error"
        assert event["code"] == "device_mismatch"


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
            "text": "你好",
        }
        response = ws.receive_json()
        assert response["type"] == "response_text"
        assert response["text"] == "你好，我在。"
        assert ws.receive_json()["state"] == "speaking"
        assert ws.receive_json()["type"] == "audio_start"
        assert ws.receive_bytes() == b"\x01\x00" * 2400
        assert ws.receive_bytes() == b"\x02\x00" * 2400
        assert ws.receive_json() == {"type": "audio_end", "turn_id": "turn-1"}
        assert ws.receive_json()["state"] == "idle"


def test_boot_greeting_streams_audio_without_a_voice_turn(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "greeting_request"})
        assert ws.receive_json()["state"] == "speaking"
        assert ws.receive_json()["type"] == "audio_start"
        assert ws.receive_bytes() == b"\x01\x00" * 2400
        assert ws.receive_bytes() == b"\x02\x00" * 2400
        assert ws.receive_json()["type"] == "audio_end"
        assert ws.receive_json()["state"] == "idle"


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


def test_unknown_event_returns_protocol_error(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "unknown"})
        event = ws.receive_json()
        assert event["type"] == "error"
        assert event["code"] == "protocol_error"


def test_cancel_turn_clears_context_and_returns_idle(app) -> None:
    with TestClient(app) as client, connect(client) as ws:
        hello(ws)
        ws.send_json({"type": "utterance_start", "turn_id": "turn-cancel"})
        assert ws.receive_json()["state"] == "recording"
        ws.send_bytes(AUDIO_ONE_SECOND)
        ws.send_json({"type": "utterance_cancel", "turn_id": "turn-cancel"})
        assert ws.receive_json() == {"type": "conversation_cleared"}
        assert ws.receive_json()["state"] == "idle"
