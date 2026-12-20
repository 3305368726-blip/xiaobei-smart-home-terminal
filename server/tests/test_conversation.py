from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.conversation import ConversationService
from app.devices import DeviceRegistry
from app.home import HomeController, HomeLayout
from app.security import hash_token
from app.telemetry import TelemetryStore


class FakeChatClient:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.calls = 0
        self.answer = "这是测试回答。"

    async def reply(self, messages: list[dict[str, str]]) -> str:
        self.calls += 1
        self.messages = messages
        return self.answer


class FakeWeatherClient:
    def __init__(self) -> None:
        self.calls = 0

    async def current_summary(self) -> str:
        self.calls += 1
        return "无锡当前9.4摄氏度，晴，体感6.6摄氏度，未来两小时降雨概率0%。"


def fixed_now() -> datetime:
    return datetime(2026, 12, 13, 10, 30, tzinfo=UTC)


def registry() -> DeviceRegistry:
    return DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "living-room-01",
                "room": "客厅",
                "voice_token_hash": hash_token("living-token"),
            },
            {
                "device_id": "bedroom-01",
                "room": "卧室",
                "voice_token_hash": hash_token("bedroom-token"),
            },
        ],
    )


def telemetry_payload(device_id: str, *, seq: int = 1) -> bytes:
    return json.dumps(
        {
            "schema": 1,
            "home_id": "home-01",
            "device_id": device_id,
            "seq": seq,
            "uptime_ms": 321000,
            "reason": "periodic",
            "sensors": {
                "dht22": {
                    "valid": True,
                    "temperature_c": 23.4,
                    "humidity_pct": 51.2,
                    "age_ms": 500,
                    "error": None,
                },
                "cjs701": {
                    "valid": True,
                    "hcho_mg_m3": 0.012,
                    "tvoc_mg_m3": 0.135,
                    "eco2_ppm": 620,
                    "temperature_c": 24.1,
                    "humidity_pct": 48.0,
                    "aqi": 35,
                    "eco_ppm": 2.5,
                    "age_ms": 900,
                    "error": None,
                },
                "light": {
                    "valid": True,
                    "raw": 1420,
                    "millivolts": 1144,
                    "error": None,
                },
                "motion": {
                    "valid": True,
                    "detected": False,
                    "error": None,
                },
            },
        }
    ).encode()


def populated_store() -> TelemetryStore:
    store = TelemetryStore(registry=registry(), stale_seconds=15)
    now = fixed_now()
    for device_id in ("living-room-01", "bedroom-01"):
        store.handle_message(
            f"xiaobei/v1/homes/home-01/devices/{device_id}/telemetry",
            telemetry_payload(device_id),
            now=now,
        )
    return store


def service() -> tuple[ConversationService, FakeChatClient, FakeWeatherClient]:
    chat = FakeChatClient()
    weather = FakeWeatherClient()
    return (
        ConversationService(
            chat=chat,
            weather=weather,
            telemetry=populated_store(),
            registry=registry(),
            now=fixed_now,
        ),
        chat,
        weather,
    )


@pytest.mark.asyncio
async def test_local_temperature_query_is_deterministic() -> None:
    conversation, chat, _ = service()

    result = await conversation.answer(
        "这里现在多少度",
        history=[],
        device_id="living-room-01",
    )

    assert result.text == "客厅当前温度23.4摄氏度，湿度51.2%。"
    assert chat.calls == 0


@pytest.mark.asyncio
async def test_room_air_quality_query_uses_registered_room() -> None:
    conversation, chat, _ = service()

    result = await conversation.answer(
        "卧室空气质量怎么样",
        history=[],
        device_id="living-room-01",
    )

    assert "卧室当前空气质量指数35" in result.text
    assert "eCO₂ 620 ppm" in result.text
    assert chat.calls == 0


@pytest.mark.asyncio
async def test_light_and_motion_queries_are_answered_locally() -> None:
    conversation, _, _ = service()

    light = await conversation.answer("这里光线怎么样", history=[], device_id="living-room-01")
    motion = await conversation.answer("客厅有人吗", history=[], device_id="living-room-01")

    assert "光照ADC 1420" in light.text
    assert motion.text == "客厅当前未检测到有人。"


@pytest.mark.asyncio
async def test_stale_sensor_data_is_rejected() -> None:
    conversation, chat, _ = service()
    conversation.now = lambda: fixed_now() + timedelta(seconds=20)

    result = await conversation.answer(
        "客厅温度多少",
        history=[],
        device_id="living-room-01",
    )

    assert result.text == "客厅的传感器数据暂时不可用。"
    assert chat.calls == 0


@pytest.mark.asyncio
async def test_general_chat_injects_home_telemetry() -> None:
    conversation, chat, _ = service()

    await conversation.answer("你好，介绍一下你自己", history=[], device_id="living-room-01")

    prompt = chat.messages[-1]["content"]
    assert "客厅" in prompt
    assert "23.4" in prompt
    assert "卧室" in prompt
    assert "小鱼" in chat.messages[0]["content"]
    assert "江北大学" not in chat.messages[0]["content"]


@pytest.mark.asyncio
async def test_weather_question_injects_live_weather() -> None:
    conversation, chat, weather = service()

    await conversation.answer("无锡今天天气怎么样", history=[], device_id="living-room-01")

    assert weather.calls == 1
    assert "体感6.6摄氏度" in chat.messages[-1]["content"]


@pytest.mark.asyncio
async def test_time_question_injects_shanghai_time() -> None:
    conversation, chat, weather = service()

    await conversation.answer("现在几点", history=[], device_id="living-room-01")

    assert weather.calls == 0
    assert "2026年12月13日 18:30" in chat.messages[-1]["content"]


@pytest.mark.asyncio
async def test_history_is_trimmed_to_six_rounds() -> None:
    conversation, _, _ = service()
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"message-{index}"}
        for index in range(20)
    ]

    result = await conversation.answer(
        "你好",
        history=history,
        device_id="living-room-01",
    )

    assert len(result.history) == 12
    assert result.history[0]["content"] == "message-10"


@pytest.mark.asyncio
async def test_display_command_is_deterministic_and_suppresses_answer_page() -> None:
    conversation, chat, _ = service()

    result = await conversation.answer(
        "切换到表情模式",
        history=[],
        device_id="living-room-01",
    )

    assert result.display_action == "face"
    assert result.show_answer is False
    assert result.text == "好的，已切换到表情页面。"
    assert chat.calls == 0


@pytest.mark.asyncio
async def test_home_layout_uses_cjs701_for_living_and_simulation_for_bedrooms() -> None:
    devices = registry()
    telemetry = populated_store()
    home = HomeController(
        layout=HomeLayout.default(home_id="home-01", registry=devices),
        telemetry=telemetry,
    )
    chat = FakeChatClient()
    conversation = ConversationService(
        chat=chat,
        weather=FakeWeatherClient(),
        telemetry=telemetry,
        registry=devices,
        home=home,
        now=fixed_now,
    )

    living = await conversation.answer(
        "客厅温度多少",
        history=[],
        device_id="living-room-01",
    )
    master = await conversation.answer(
        "主卧温度多少",
        history=[],
        device_id="living-room-01",
    )
    secondary_air = await conversation.answer(
        "次卧空气质量怎么样",
        history=[],
        device_id="living-room-01",
    )

    assert "24.1" in living.text
    assert "48" in living.text
    assert "24" in master.text
    assert "52" in master.text
    assert "模拟数据" in master.text
    assert "空气质量指数28" in secondary_air.text
    assert "模拟数据" in secondary_air.text
