from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.conversation import ConversationService
from app.dashboard_auth import LoginLimiter, SessionSigner, hash_password, verify_password
from app.devices import DeviceRegistry
from app.home import HomeController, HomeLayout
from app.main import create_app
from app.security import hash_token
from app.telemetry import TelemetryStore

PASSWORD = "correct-horse-battery"
CSRF = {"X-Xiaobei-CSRF": "1"}


class FakeASR:
    def __init__(self, text: str = "你好") -> None:
        self.text = text

    async def transcribe(self, wav: bytes) -> str:
        assert wav.startswith(b"RIFF")
        return self.text


class FakeTTS:
    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        yield b"\x01\x00" * 100


class FakeChat:
    async def reply(self, messages: list[dict[str, str]]) -> str:
        return "普通回答。"


class FakeWeather:
    async def current_summary(self) -> str:
        return "无锡晴。"


def fixed_now() -> datetime:
    return datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


def make_app(asr_text: str = "你好"):
    registry = DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token("living-token"),
            }
        ],
    )
    telemetry = TelemetryStore(registry=registry, stale_seconds=15)
    layout = HomeLayout.default(home_id="home-01", registry=registry)
    home = HomeController(layout=layout, telemetry=telemetry)
    conversation = ConversationService(
        chat=FakeChat(),
        weather=FakeWeather(),
        telemetry=telemetry,
        registry=registry,
        home=home,
        now=fixed_now,
    )
    settings = Settings(
        device_id="living-room-01",
        device_token_hash=hash_token("living-token"),
        deepseek_api_key="unused-in-tests",
        home_id="home-01",
        home_config_path="",
        home_state_path="",
        mqtt_enabled=False,
        dashboard_password_hash=hash_password(PASSWORD),
        dashboard_session_secret="test-session-secret",
        dashboard_cookie_secure=True,
    )
    app = create_app(
        settings=settings,
        asr=FakeASR(asr_text),
        conversation=conversation,
        tts=FakeTTS(),
        device_registry=registry,
        telemetry_store=telemetry,
        home_controller=home,
    )
    return app, home


def login(client: TestClient) -> None:
    response = client.post("/v1/dashboard/login", json={"password": PASSWORD})
    assert response.status_code == 200


def test_password_hashing_and_session_signing() -> None:
    encoded = hash_password("a-strong-password", salt=b"0123456789abcdef")
    assert encoded.startswith("scrypt$")
    assert verify_password("a-strong-password", encoded) is True
    assert verify_password("wrong", encoded) is False

    signer = SessionSigner("secret", ttl_seconds=60)
    now = fixed_now()
    token = signer.issue(now)
    assert signer.verify(token, now + timedelta(seconds=30)) is True
    assert signer.verify(token, now + timedelta(seconds=61)) is False
    assert signer.verify(token + "x", now) is False


def test_login_limiter_blocks_after_five_failures() -> None:
    limiter = LoginLimiter(max_attempts=5, window_seconds=300)
    now = fixed_now()
    for index in range(5):
        assert limiter.allow("ip", now + timedelta(seconds=index)) is True
        limiter.record_failure("ip", now + timedelta(seconds=index))
    assert limiter.allow("ip", now + timedelta(seconds=10)) is False
    assert limiter.allow("ip", now + timedelta(seconds=301)) is True


def test_dashboard_requires_login_and_secure_cookie() -> None:
    app, _ = make_app()
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/v1/dashboard/auth").json() == {
            "configured": True,
            "authenticated": False,
        }
        assert client.get("/v1/dashboard/state").status_code == 401
        assert (
            client.post("/v1/dashboard/login", json={"password": "wrong"}).status_code
            == 401
        )
        response = client.post(
            "/v1/dashboard/login",
            json={"password": PASSWORD},
        )
        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie
        assert "secure" in cookie
        assert "samesite=strict" in cookie
        assert client.get("/v1/dashboard/state").status_code == 200


def test_dashboard_appliance_and_simulation_actions_require_csrf() -> None:
    app, _ = make_app()
    with TestClient(app, base_url="https://testserver") as client:
        login(client)
        missing_header = client.post(
            "/v1/dashboard/appliances/living_light/state",
            json={"on": True},
        )
        assert missing_header.status_code == 403

        response = client.post(
            "/v1/dashboard/appliances/living_light/state",
            json={"on": True},
            headers=CSRF,
        )
        assert response.status_code == 200
        states = {
            item["appliance_id"]: item["on"]
            for item in response.json()["appliances"]
        }
        assert states["living_light"] is True

        simulation = client.post(
            "/v1/dashboard/rooms/master_bedroom/simulation",
            json={"occupied": True, "dark": True},
            headers=CSRF,
        )
        assert simulation.status_code == 200
        master_light = next(
            item
            for item in simulation.json()["appliances"]
            if item["appliance_id"] == "master_light"
        )
        assert master_light["on"] is True

        real_room = client.post(
            "/v1/dashboard/rooms/living_room/simulation",
            json={"occupied": True, "dark": True},
            headers=CSRF,
        )
        assert real_room.status_code == 400


def test_dashboard_automation_validation_and_update() -> None:
    app, _ = make_app()
    with TestClient(app, base_url="https://testserver") as client:
        login(client)
        invalid = client.patch(
            "/v1/dashboard/automation",
            json={"dark_threshold_raw": 5000},
            headers=CSRF,
        )
        assert invalid.status_code == 400

        updated = client.patch(
            "/v1/dashboard/automation",
            json={
                "auto_light_enabled": False,
                "auto_vacuum_enabled": False,
                "auto_purifier_enabled": False,
                "purifier_aqi_threshold": 120,
                "dark_threshold_raw": 1800,
                "dark_when": "above",
                "occupancy_off_delay_seconds": 180,
            },
            headers=CSRF,
        )
        assert updated.status_code == 200
        assert updated.json()["automation"] == {
            "auto_light_enabled": False,
            "auto_vacuum_enabled": False,
            "auto_purifier_enabled": False,
            "purifier_aqi_threshold": 120,
            "dark_threshold_raw": 1800,
            "dark_when": "above",
            "occupancy_off_delay_seconds": 180,
        }


def test_dashboard_websocket_rejects_unauthenticated_client() -> None:
    app, _ = make_app()
    with TestClient(app, base_url="https://testserver") as client:
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            client.websocket_connect("/v1/dashboard/stream"),
        ):
            pass
        assert exc.value.code == 4401


def test_dashboard_websocket_sends_initial_snapshot() -> None:
    app, _ = make_app()
    with TestClient(app, base_url="https://testserver") as client:
        login(client)
        token = client.cookies.get("xiaobei_session")
        assert token
        with client.websocket_connect(
            "/v1/dashboard/stream",
            headers={"Cookie": f"xiaobei_session={token}"},
        ) as websocket:
            event = websocket.receive_json()
            assert event["type"] == "snapshot"
            assert len(event["data"]["appliances"]) == 7


def test_dashboard_websocket_keeps_clock_heartbeat_when_state_is_unchanged() -> None:
    app, _ = make_app()
    with TestClient(app, base_url="https://testserver") as client:
        login(client)
        token = client.cookies.get("xiaobei_session")
        assert token
        with client.websocket_connect(
            "/v1/dashboard/stream",
            headers={"Cookie": f"xiaobei_session={token}"},
        ) as websocket:
            first = websocket.receive_json()
            second = websocket.receive_json()
            assert first["type"] == "snapshot"
            assert second["type"] == "snapshot"
            assert second["data"]["server_time"] != first["data"]["server_time"]


def test_voice_turn_executes_command_and_remembers_last_appliance() -> None:
    app, home = make_app(asr_text="打开客厅灯")
    with TestClient(app, base_url="https://testserver") as client:
        with client.websocket_connect(
            "/v1/device/session",
            headers={"Authorization": "Bearer living-token"},
        ) as ws:
            ws.send_json(
                {
                    "type": "hello",
                    "protocol": 1,
                    "device_id": "living-room-01",
                    "fw_version": "0.7.1",
                }
            )
            assert ws.receive_json()["type"] == "ready"
            assert ws.receive_json()["state"] == "idle"
            ws.send_json({"type": "utterance_start", "turn_id": "turn-1"})
            assert ws.receive_json()["state"] == "recording"
            ws.send_bytes(b"\x00\x00" * 8000)
            ws.send_json(
                {
                    "type": "utterance_end",
                    "turn_id": "turn-1",
                    "duration_ms": 1000,
                }
            )
            assert ws.receive_json()["state"] == "thinking"
            assert ws.receive_json()["text"] == "打开客厅灯"
            response = ws.receive_json()
            assert response["text"] == "已打开客厅灯。"

        states = {item["appliance_id"]: item["on"] for item in home.snapshot()["appliances"]}
        assert states["living_light"] is True
