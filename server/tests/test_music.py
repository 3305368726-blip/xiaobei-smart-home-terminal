from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.conversation import ConversationService
from app.devices import DeviceRegistry
from app.main import create_app
from app.music import MusicService
from app.security import hash_token
from app.telemetry import TelemetryStore


class FakeChat:
    def __init__(self) -> None:
        self.calls = 0

    async def reply(self, messages: list[dict[str, str]]) -> str:
        self.calls += 1
        return "这是普通回答。"


class FakeWeather:
    async def current_summary(self) -> str:
        return "无锡晴。"


class FakeASR:
    async def transcribe(self, wav: bytes) -> str:
        return "播放音乐"


class FakeTTS:
    async def synthesize(self, text: str):
        yield b"\x00\x00" * 100


def make_library(tmp_path: Path) -> MusicService:
    for filename in ("morning.flac", "warm.flac"):
        (tmp_path / filename).write_bytes(b"test")
    (tmp_path / "music_manifest.json").write_text(
        json.dumps(
            [
                {
                    "track_id": "morning",
                    "file": "morning.flac",
                    "title": "Morning Circuit",
                    "artist": "Xiaoyu Studio",
                },
                {
                    "track_id": "warm",
                    "file": "warm.flac",
                    "title": "Warm Window",
                    "artist": "Xiaoyu Studio",
                },
            ]
        ),
        encoding="utf-8",
    )
    return MusicService(tmp_path)


def test_music_commands_cover_play_next_pause_continue_and_stop(tmp_path: Path) -> None:
    music = make_library(tmp_path)

    played = music.handle_command("播放音乐", "device-01")
    assert played is not None
    assert played.action == "play"
    assert played.track is not None
    assert played.track.track_id == "morning"
    assert played.track.stream_path == "/v1/music/stream/morning"

    next_track = music.handle_command("下一首", "device-01")
    assert next_track is not None
    assert next_track.action == "play"
    assert next_track.track is not None
    assert next_track.track.track_id == "warm"

    paused = music.handle_command("暂停音乐", "device-01")
    assert paused is not None
    assert paused.action == "pause"

    continued = music.handle_command("继续播放", "device-01")
    assert continued is not None
    assert continued.action == "play"
    assert continued.track is not None
    assert continued.track.track_id == "warm"

    stopped = music.handle_command("停止音乐", "device-01")
    assert stopped is not None
    assert stopped.action == "stop"


def test_music_manifest_rejects_path_traversal(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.flac"
    outside.write_bytes(b"test")
    (tmp_path / "music_manifest.json").write_text(
        json.dumps(
            [
                {
                    "track_id": "escape",
                    "file": "../outside.flac",
                    "title": "Escape",
                }
            ]
        ),
        encoding="utf-8",
    )

    assert MusicService(tmp_path).tracks() == []


def test_music_command_bypasses_chat_client(tmp_path: Path) -> None:
    registry = DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "device-01",
                "room": "客厅",
                "voice_token_hash": hash_token("token"),
            }
        ],
    )
    chat = FakeChat()
    service = ConversationService(
        chat=chat,
        weather=FakeWeather(),
        telemetry=TelemetryStore(registry=registry),
        registry=registry,
        music=make_library(tmp_path),
    )

    answer = asyncio.run(
        service.answer("播放音乐", history=[], device_id="device-01")
    )
    assert answer.music_action == "play"
    assert answer.music_track_id == "morning"
    assert answer.music_stream_path == "/v1/music/stream/morning"
    assert chat.calls == 0


def test_music_stream_requires_device_token_and_streams_pcm(
    tmp_path: Path,
    monkeypatch,
) -> None:
    registry = DeviceRegistry.from_records(
        home_id="home-01",
        records=[
            {
                "device_id": "device-01",
                "room": "客厅",
                "voice_token_hash": hash_token("token"),
            }
        ],
    )
    settings = Settings(
        device_id="device-01",
        deepseek_api_key="unused",
        home_id="home-01",
        mqtt_enabled=False,
        music_dir=str(tmp_path),
        ffmpeg_binary=str(Path(__file__)),
    )
    conversation = ConversationService(
        chat=FakeChat(),
        weather=FakeWeather(),
        telemetry=TelemetryStore(registry=registry),
        registry=registry,
        music=make_library(tmp_path),
    )
    app = create_app(
        settings=settings,
        asr=FakeASR(),
        conversation=conversation,
        tts=FakeTTS(),
        device_registry=registry,
        music_service=MusicService(tmp_path),
    )

    async def fake_stream(path: Path, ffmpeg_binary: str):
        assert path.name == "morning.flac"
        assert ffmpeg_binary == str(Path(__file__))
        yield b"\x00\x00" * 480

    monkeypatch.setattr("app.main._stream_music_pcm", fake_stream)

    with TestClient(app) as client:
        assert client.get("/v1/music/stream/morning").status_code == 401
        response = client.get(
            "/v1/music/stream/morning",
            headers={"Authorization": "Bearer token"},
        )
        assert response.status_code == 200
        assert response.headers["x-audio-format"] == "s16le"
        assert response.content == b"\x00\x00" * 480
        assert client.get(
            "/v1/music/stream/missing",
            headers={"Authorization": "Bearer token"},
        ).status_code == 404
