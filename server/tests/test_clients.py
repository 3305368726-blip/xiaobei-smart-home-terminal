from __future__ import annotations

import httpx
import pytest

from app.deepseek import DeepSeekClient
from app.weather import WeatherClient


@pytest.mark.asyncio
async def test_deepseek_client_uses_official_asr_chat_and_tts_paths() -> None:
    seen: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.path == "/v1/tools/asr":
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
async def test_weather_client_accepts_configurable_location() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["latitude"] == "31.5"
        assert request.url.params["longitude"] == "120.5"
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
        client = WeatherClient(
            http_client=http,
            latitude=31.5,
            longitude=120.5,
            location_name="测试小区",
        )
        summary = await client.current_summary()

    assert summary.startswith("测试小区当前9.4摄氏度")
