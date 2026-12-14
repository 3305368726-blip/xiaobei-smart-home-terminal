"""Archived campus-assistant conversation tests."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.conversation import ConversationService
from app.deepseek import DeepSeekClient
from app.knowledge import KnowledgeBase
from app.weather import WeatherClient

KNOWLEDGE_PATH = Path(__file__).parents[1] / "data" / "knowledge.json"


class FakeChatClient:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.answer = "这是测试回答。"

    async def reply(self, messages: list[dict[str, str]]) -> str:
        self.messages = messages
        return self.answer


class FakeWeatherClient:
    def __init__(self) -> None:
        self.calls = 0

    async def current_summary(self) -> str:
        self.calls += 1
        return "无锡当前9.4摄氏度，晴，体感6.6摄氏度，未来两小时降雨概率0%。"


def fixed_now() -> datetime:
    return datetime(2026, 11, 28, 10, 30, tzinfo=ZoneInfo("Asia/Shanghai"))


@pytest.mark.asyncio
async def test_weather_question_injects_live_weather() -> None:
    chat = FakeChatClient()
    weather = FakeWeatherClient()
    service = ConversationService(
        chat=chat,
        weather=weather,
        knowledge=KnowledgeBase.from_file(KNOWLEDGE_PATH),
        now=fixed_now,
    )

    await service.answer("无锡今天天气怎么样", history=[])

    assert weather.calls == 1
    assert "体感6.6摄氏度" in chat.messages[-1]["content"]


@pytest.mark.asyncio
async def test_time_question_injects_shanghai_time() -> None:
    chat = FakeChatClient()
    weather = FakeWeatherClient()
    service = ConversationService(
        chat=chat,
        weather=weather,
        knowledge=KnowledgeBase.from_file(KNOWLEDGE_PATH),
        now=fixed_now,
    )

    await service.answer("现在几点", history=[])

    assert weather.calls == 0
    assert "2026年11月28日 10:30" in chat.messages[-1]["content"]


@pytest.mark.asyncio
async def test_campus_question_puts_grounded_entry_in_prompt() -> None:
    chat = FakeChatClient()
    service = ConversationService(
        chat=chat,
        weather=FakeWeatherClient(),
        knowledge=KnowledgeBase.from_file(KNOWLEDGE_PATH),
        now=fixed_now,
    )

    result = await service.answer("图书馆周末几点关门", history=[])

    assert "周末图书馆8点开馆" in chat.messages[-1]["content"]
    assert result.source_ids[0] == "library-weekend"


@pytest.mark.asyncio
async def test_unknown_campus_question_requires_explicit_disclaimer() -> None:
    chat = FakeChatClient()
    service = ConversationService(
        chat=chat,
        weather=FakeWeatherClient(),
        knowledge=KnowledgeBase.from_file(KNOWLEDGE_PATH),
        now=fixed_now,
    )

    await service.answer("量子纠缠怎么证明", history=[])

    assert "暂无江北大学正式资料" in chat.messages[-1]["content"]


@pytest.mark.asyncio
async def test_history_is_trimmed_to_six_rounds() -> None:
    chat = FakeChatClient()
    service = ConversationService(
        chat=chat,
        weather=FakeWeatherClient(),
        knowledge=KnowledgeBase.from_file(KNOWLEDGE_PATH),
        now=fixed_now,
    )
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"message-{index}"}
        for index in range(20)
    ]

    result = await service.answer("你好", history=history)

    assert len(result.history) == 12
    assert result.history[0]["content"] == "message-10"


@pytest.mark.asyncio
async def test_deepseek_client_uses_official_asr_chat_and_tts_paths() -> None:
    seen: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.path == "/v1/tools/asr":
            assert request.headers["Authorization"] == "Bearer test-key"
            return httpx.Response(200, json={"text": "你好", "duration_ms": 800})
        if request.url.path == "/chat/completions":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "你好，我是小北。"}}]},
            )
        if request.url.path == "/v1/tools/tts":
            return httpx.Response(200, content=b"\x01\x02\x03\x04")
        raise AssertionError(f"unexpected request: {request.url}")

    async with httpx.AsyncClient(
        base_url="https://api.deepseek.test",
        transport=httpx.MockTransport(handler),
    ) as http:
        client = DeepSeekClient(api_key="test-key", http_client=http)

        assert await client.transcribe(b"RIFF-test") == "你好"
        assert await client.reply([{"role": "user", "content": "你好"}]) == "你好，我是小北。"
        chunks = [chunk async for chunk in client.synthesize("你好")]

    assert b"".join(chunks) == b"\x01\x02\x03\x04"
    assert seen == [
        ("POST", "/v1/tools/asr"),
        ("POST", "/chat/completions"),
        ("POST", "/v1/tools/tts"),
    ]


@pytest.mark.asyncio
async def test_weather_client_formats_wuxi_current_conditions() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["latitude"] == "31.4912"
        assert request.url.params["longitude"] == "120.3119"
        assert request.url.params["timezone"] == "Asia/Shanghai"
        return httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": 9.4,
                    "relative_humidity_2m": 76,
                    "apparent_temperature": 6.6,
                    "weather_code": 0,
                    "wind_speed_10m": 11.2,
                },
                "daily": {"precipitation_probability_max": [0, 10]},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = WeatherClient(http_client=http)
        summary = await client.current_summary()

    assert summary == "无锡当前9.4摄氏度，晴，体感6.6摄氏度，未来两小时降雨概率0%。"
