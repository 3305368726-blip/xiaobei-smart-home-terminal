from __future__ import annotations

import asyncio
import base64
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse

from app.config import Settings
from app.conversation import ConversationService
from app.dashboard import router as dashboard_router
from app.dashboard_auth import DashboardAuth
from app.deepseek import DeepSeekClient
from app.devices import DeviceRegistry
from app.display_render import render_answer_pages
from app.home import HomeController, HomeLayout
from app.mqtt_bridge import run_mqtt_command_publisher, run_mqtt_subscriber
from app.music import MusicService
from app.protocol import ProtocolError, parse_client_event
from app.security import RateLimiter
from app.session import ActiveTurn, FailureGate, SessionStore, pcm_to_wav
from app.telemetry import TelemetryStore
from app.weather import WeatherClient

LOGGER = logging.getLogger("xiaobei")
if not LOGGER.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    LOGGER.addHandler(_handler)
    LOGGER.setLevel(logging.INFO)
    LOGGER.propagate = False
SAMPLE_RATE_IN = 16000
SAMPLE_RATE_OUT = 24000
MIN_UTTERANCE_MS = 500
BOOT_GREETING = "很高兴见到你"


def create_app(
    *,
    settings: Settings | None = None,
    asr: Any | None = None,
    conversation: ConversationService | None = None,
    tts: Any | None = None,
    sessions: SessionStore | None = None,
    rate_limiter: RateLimiter | None = None,
    failure_gate: FailureGate | None = None,
    device_registry: DeviceRegistry | None = None,
    telemetry_store: TelemetryStore | None = None,
    home_controller: HomeController | None = None,
    dashboard_auth: DashboardAuth | None = None,
    music_service: MusicService | None = None,
) -> FastAPI:
    resolved_settings = settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal resolved_settings
        owned: list[Any] = []
        mqtt_tasks: list[asyncio.Task[None]] = []
        if resolved_settings is None:
            resolved_settings = Settings.from_env()

        registry = device_registry or _load_registry(resolved_settings)
        if registry.home_id != resolved_settings.home_id:
            raise ValueError("device registry home_id does not match XIAOBEI_HOME_ID")
        store = telemetry_store or TelemetryStore(
            registry=registry,
            stale_seconds=resolved_settings.telemetry_stale_seconds,
        )
        if home_controller is not None:
            home = home_controller
        else:
            if resolved_settings.home_config_path:
                config_path = Path(resolved_settings.home_config_path)
                layout = (
                    HomeLayout.from_file(config_path)
                    if config_path.exists()
                    else HomeLayout.default(home_id=registry.home_id, registry=registry)
                )
            else:
                layout = HomeLayout.default(home_id=registry.home_id, registry=registry)
            layout.validate(registry)
            home = HomeController(
                layout=layout,
                telemetry=store,
                state_path=resolved_settings.home_state_path or None,
            )
        music = music_service
        if music is None and resolved_settings.music_enabled:
            music = MusicService(resolved_settings.music_dir)

        if asr is None or conversation is None or tts is None:
            deepseek = DeepSeekClient(
                api_key=resolved_settings.deepseek_api_key,
                base_url=resolved_settings.deepseek_base_url,
                model=resolved_settings.deepseek_model,
            )
            weather = WeatherClient(
                base_url=resolved_settings.weather_base_url,
                latitude=resolved_settings.weather_latitude,
                longitude=resolved_settings.weather_longitude,
                location_name=resolved_settings.weather_location_name,
            )
            owned.extend([deepseek, weather])
            active_asr = asr or deepseek
            active_tts = tts or deepseek
            active_conversation = conversation or ConversationService(
                chat=deepseek,
                weather=weather,
                telemetry=store,
                registry=registry,
                home=home,
                music=music,
            )
        else:
            active_asr = asr
            active_tts = tts
            active_conversation = conversation

        app.state.settings = resolved_settings
        app.state.device_registry = registry
        app.state.telemetry = store
        app.state.home = home
        app.state.asr = active_asr
        app.state.conversation = active_conversation
        app.state.tts = active_tts
        app.state.music = music
        app.state.sessions = sessions or SessionStore(
            idle_seconds=resolved_settings.session_idle_seconds
        )
        app.state.rate_limiter = rate_limiter or RateLimiter(
            per_minute=resolved_settings.per_minute_limit,
            per_day=resolved_settings.per_day_limit,
        )
        app.state.failure_gate = failure_gate or FailureGate()
        app.state.dashboard_auth = dashboard_auth or DashboardAuth(
            password_hash=resolved_settings.dashboard_password_hash,
            session_secret=resolved_settings.dashboard_session_secret,
            ttl_seconds=resolved_settings.dashboard_session_seconds,
            cookie_secure=resolved_settings.dashboard_cookie_secure,
        )

        if resolved_settings.mqtt_enabled:
            if not resolved_settings.mqtt_gateway_password:
                raise ValueError("XIAOBEI_MQTT_GATEWAY_PASSWORD is required")
            mqtt_tasks = [
                asyncio.create_task(
                    run_mqtt_subscriber(resolved_settings, store),
                    name="xiaobei-mqtt-subscriber",
                ),
                asyncio.create_task(
                    run_mqtt_command_publisher(resolved_settings, home),
                    name="xiaobei-mqtt-commands",
                ),
            ]
            app.state.mqtt_tasks = mqtt_tasks
        try:
            yield
        finally:
            if mqtt_tasks:
                for task in mqtt_tasks:
                    task.cancel()
                await asyncio.gather(*mqtt_tasks, return_exceptions=True)
            for resource in reversed(owned):
                close = getattr(resource, "aclose", None)
                if close is not None:
                    await close()

    app = FastAPI(title="Xiaoyu Smart Home Terminal", version="0.9.7", lifespan=lifespan)
    app.include_router(dashboard_router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/v1/music/stream/{track_id}")
    async def music_stream(track_id: str, request: Request) -> StreamingResponse:
        settings_value: Settings = request.app.state.settings
        registry: DeviceRegistry = request.app.state.device_registry
        authenticated = _authenticate_header(
            registry,
            request.headers.get("authorization", ""),
        )
        if authenticated is None:
            raise HTTPException(status_code=401, detail="unauthorized")
        music: MusicService | None = request.app.state.music
        if music is None:
            raise HTTPException(status_code=503, detail="music is disabled")
        track = music.track(track_id)
        if track is None:
            raise HTTPException(status_code=404, detail="track not found")
        ffmpeg_binary = Path(settings_value.ffmpeg_binary)
        if not ffmpeg_binary.is_file():
            raise HTTPException(status_code=503, detail="ffmpeg unavailable")
        LOGGER.info(
            "music_stream_started device_id=%s track_id=%s",
            authenticated.device_id,
            track_id,
        )
        return StreamingResponse(
            _stream_music_pcm(track.path, str(ffmpeg_binary)),
            media_type=f"audio/L16;rate={SAMPLE_RATE_OUT};channels=1",
            headers={
                "Cache-Control": "no-store",
                "X-Audio-Format": "s16le",
                "X-Sample-Rate": str(SAMPLE_RATE_OUT),
                "X-Channels": "1",
            },
        )

    @app.websocket("/v1/device/session")
    async def device_session(websocket: WebSocket) -> None:
        await websocket.accept()
        settings_value: Settings = websocket.app.state.settings
        registry: DeviceRegistry = websocket.app.state.device_registry
        authorization = websocket.headers.get("authorization", "")
        supplied_token = (
            authorization.removeprefix("Bearer ").strip()
            if authorization.startswith("Bearer ")
            else ""
        )
        authenticated = registry.match_token(supplied_token) if supplied_token else None
        if authenticated is None:
            await websocket.close(code=4401, reason="unauthorized")
            return

        hello_received = False
        greeting_played = False
        active_turn: ActiveTurn | None = None
        max_bytes = SAMPLE_RATE_IN * 2 * settings_value.max_audio_seconds
        session_id = str(uuid.uuid4())

        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("bytes") is not None:
                    if active_turn is None:
                        await _send_error(
                            websocket, "unexpected_audio", "audio started without turn"
                        )
                        continue
                    try:
                        previous_bytes = active_turn.byte_count
                        active_turn.append(message["bytes"], max_bytes=max_bytes)
                        if (
                            previous_bytes == 0
                            or active_turn.byte_count // 16384
                            > previous_bytes // 16384
                        ):
                            LOGGER.info(
                                "turn_audio device_id=%s turn_id=%s bytes=%d",
                                authenticated.device_id,
                                active_turn.turn_id,
                                active_turn.byte_count,
                            )
                    except ValueError:
                        active_turn = None
                        await _send_error(websocket, "audio_too_large", "audio exceeded limit")
                        await _send_state(websocket, "idle")
                    continue

                raw = message.get("text")
                if raw is None:
                    continue
                try:
                    event = parse_client_event(raw)
                except ProtocolError:
                    await _send_error(websocket, "protocol_error", "invalid device event")
                    continue

                if event.type == "hello":
                    if int(event.payload.get("protocol", 0)) != 1:
                        await _send_error(
                            websocket, "protocol_version", "only protocol 1 is supported", False
                        )
                        await websocket.close(code=4400)
                        return
                    if event.payload.get("device_id") != authenticated.device_id:
                        await _send_error(
                            websocket, "device_mismatch", "device is not allowed", False
                        )
                        await websocket.close(code=4403)
                        return
                    hello_received = True
                    LOGGER.info(
                        "device_ready device_id=%s room=%s fw_version=%s",
                        authenticated.device_id,
                        authenticated.room,
                        str(event.payload.get("fw_version", "unknown"))[:24],
                    )
                    await websocket.send_json({"type": "ready", "session_id": session_id})
                    await _send_state(websocket, "idle")
                    continue

                if not hello_received:
                    await _send_error(websocket, "hello_required", "send hello first")
                    continue

                if event.type == "greeting_request":
                    if greeting_played:
                        await _send_error(
                            websocket,
                            "greeting_already_played",
                            "boot greeting was already played",
                        )
                        continue
                    if active_turn is not None:
                        await _send_error(
                            websocket, "turn_busy", "finish or cancel the active turn first"
                        )
                        continue
                    greeting_played = True
                    await _stream_greeting(websocket)
                    continue

                if event.type == "clear_conversation":
                    websocket.app.state.sessions.clear(authenticated.device_id)
                    await websocket.send_json({"type": "conversation_cleared"})
                    await _send_state(websocket, "idle")
                    continue

                if event.type == "utterance_start":
                    if active_turn is not None:
                        await _send_error(
                            websocket, "turn_busy", "finish or cancel the active turn first"
                        )
                        continue
                    now = datetime.now(UTC)
                    if not websocket.app.state.failure_gate.allow(authenticated.device_id, now):
                        await _send_error(
                            websocket,
                            "failure_cooldown",
                            "too many failures; wait before retrying",
                            True,
                        )
                        await _send_state(websocket, "idle")
                        continue
                    if not websocket.app.state.rate_limiter.allow(
                        authenticated.device_id, now
                    ):
                        await _send_error(websocket, "rate_limited", "turn limit reached", True)
                        await _send_state(websocket, "idle")
                        continue
                    active_turn = ActiveTurn(turn_id=str(event.payload["turn_id"]))
                    LOGGER.info(
                        "turn_started device_id=%s turn_id=%s",
                        authenticated.device_id,
                        active_turn.turn_id,
                    )
                    await _send_state(websocket, "recording")
                    continue

                if event.type == "utterance_cancel":
                    if active_turn is None or event.payload["turn_id"] != active_turn.turn_id:
                        await _send_error(websocket, "turn_mismatch", "no matching active turn")
                        continue
                    active_turn = None
                    websocket.app.state.sessions.clear(authenticated.device_id)
                    await websocket.send_json({"type": "conversation_cleared"})
                    await _send_state(websocket, "idle")
                    continue

                if event.type == "utterance_end":
                    if active_turn is None or event.payload["turn_id"] != active_turn.turn_id:
                        await _send_error(websocket, "turn_mismatch", "no matching active turn")
                        continue
                    duration_ms = int(event.payload.get("duration_ms", 0))
                    if not (
                        MIN_UTTERANCE_MS
                        <= duration_ms
                        <= settings_value.max_audio_seconds * 1000
                    ):
                        active_turn = None
                        await _send_error(
                            websocket,
                            "invalid_duration",
                            "recording must be between 0.5 and 15 seconds",
                        )
                        await _send_state(websocket, "idle")
                        continue

                    turn = active_turn
                    active_turn = None
                    LOGGER.info(
                        "turn_audio device_id=%s turn_id=%s duration_ms=%d bytes=%d",
                        authenticated.device_id,
                        turn.turn_id,
                        duration_ms,
                        turn.byte_count,
                    )
                    await _send_state(websocket, "thinking")
                    try:
                        transcript = await websocket.app.state.asr.transcribe(
                            pcm_to_wav(turn.pcm)
                        )
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("asr_failed code=%s", type(exc).__name__)
                        websocket.app.state.failure_gate.record_failure(
                            authenticated.device_id, datetime.now(UTC)
                        )
                        await _send_error(websocket, "asr_error", "speech recognition failed")
                        await _send_state(websocket, "idle")
                        continue

                    await websocket.send_json(
                        {"type": "asr_final", "turn_id": turn.turn_id, "text": transcript}
                    )
                    LOGGER.info(
                        "asr_ok device_id=%s turn_id=%s chars=%d",
                        authenticated.device_id,
                        turn.turn_id,
                        len(transcript),
                    )
                    now = datetime.now(UTC)
                    history = websocket.app.state.sessions.history(
                        authenticated.device_id, now
                    )
                    last_appliance_id = websocket.app.state.sessions.last_appliance(
                        authenticated.device_id, now
                    )
                    try:
                        answer = await websocket.app.state.conversation.answer(
                            transcript,
                            history=history,
                            device_id=authenticated.device_id,
                            last_appliance_id=last_appliance_id,
                        )
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("chat_failed code=%s", type(exc).__name__)
                        websocket.app.state.failure_gate.record_failure(
                            authenticated.device_id, datetime.now(UTC)
                        )
                        await _send_error(
                            websocket, "chat_error", "assistant is temporarily unavailable"
                        )
                        await _send_state(websocket, "idle")
                        continue
                    websocket.app.state.sessions.update(
                        authenticated.device_id,
                        answer.history,
                        now,
                        last_appliance_id=answer.last_appliance_id,
                    )
                    if answer.display_action is not None:
                        await websocket.send_json(
                            {
                                "type": "display_action",
                                "turn_id": turn.turn_id,
                                "mode": answer.display_action,
                            }
                        )
                    await websocket.send_json(
                        {
                            "type": "response_text",
                            "turn_id": turn.turn_id,
                            "text": answer.text,
                            "show_as_answer": answer.show_answer,
                        }
                    )
                    if answer.show_answer:
                        settings_value: Settings = websocket.app.state.settings
                        try:
                            pages = render_answer_pages(
                                answer.text,
                                font_path=Path(settings_value.display_font_path),
                                max_pages=settings_value.display_max_pages,
                            )
                        except Exception as exc:  # noqa: BLE001 - display must not block speech
                            LOGGER.warning(
                                "display_render_failed code=%s",
                                type(exc).__name__,
                            )
                        else:
                            for page in pages:
                                await websocket.send_json(
                                    {
                                        "type": "display_page",
                                        "turn_id": turn.turn_id,
                                        "page_index": page.index,
                                        "page_count": page.count,
                                        "width": page.width,
                                        "height": page.height,
                                        "format": "mono1",
                                        "data": base64.b64encode(page.pixels).decode(
                                            "ascii"
                                        ),
                                    }
                                )
                    LOGGER.info(
                        "chat_ok device_id=%s turn_id=%s chars=%d",
                        authenticated.device_id,
                        turn.turn_id,
                        len(answer.text),
                    )
                    if answer.music_action is not None:
                        music_event: dict[str, Any] = {
                            "type": "music_action",
                            "action": answer.music_action,
                        }
                        if answer.music_track_id:
                            music_event["track_id"] = answer.music_track_id
                        if answer.music_title:
                            music_event["title"] = answer.music_title
                        if answer.music_stream_path:
                            music_event["stream_url"] = _absolute_stream_url(
                                websocket,
                                answer.music_stream_path,
                            )
                        await websocket.send_json(music_event)
                        LOGGER.info(
                            "music_action device_id=%s action=%s track_id=%s",
                            authenticated.device_id,
                            answer.music_action,
                            answer.music_track_id or "-",
                        )
                    if answer.music_action == "play":
                        websocket.app.state.failure_gate.record_success(
                            authenticated.device_id
                        )
                        continue
                    await _send_state(websocket, "speaking")
                    await websocket.send_json(
                        {
                            "type": "audio_start",
                            "turn_id": turn.turn_id,
                            "sample_rate": SAMPLE_RATE_OUT,
                            "channels": 1,
                            "format": "s16le",
                        }
                    )
                    audio_bytes = 0
                    try:
                        async for audio_chunk in websocket.app.state.tts.synthesize(
                            answer.text
                        ):
                            if audio_chunk:
                                audio_bytes += len(audio_chunk)
                                await websocket.send_bytes(audio_chunk)
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("tts_failed code=%s", type(exc).__name__)
                        websocket.app.state.failure_gate.record_failure(
                            authenticated.device_id, datetime.now(UTC)
                        )
                        await _send_error(websocket, "tts_error", "speech synthesis failed")
                        await _send_state(websocket, "idle")
                        continue
                    LOGGER.info(
                        "tts_ok device_id=%s turn_id=%s bytes=%d",
                        authenticated.device_id,
                        turn.turn_id,
                        audio_bytes,
                    )
                    await websocket.send_json({"type": "audio_end", "turn_id": turn.turn_id})
                    await _send_state(websocket, "idle")
                    websocket.app.state.failure_gate.record_success(
                        authenticated.device_id
                    )

        except WebSocketDisconnect:
            return

    return app


def _load_registry(settings: Settings) -> DeviceRegistry:
    path = Path(settings.device_registry_path) if settings.device_registry_path else None
    if path is not None and path.exists():
        return DeviceRegistry.from_file(path)
    if settings.device_token_hash:
        return DeviceRegistry.legacy(
            home_id=settings.home_id,
            device_id=settings.device_id,
            token_hash=settings.device_token_hash,
        )
    raise ValueError("no device registry or legacy device token configured")


def _authenticate_header(registry: DeviceRegistry, authorization: str):
    supplied_token = (
        authorization.removeprefix("Bearer ").strip()
        if authorization.startswith("Bearer ")
        else ""
    )
    return registry.match_token(supplied_token) if supplied_token else None


def _absolute_stream_url(websocket: WebSocket, stream_path: str) -> str:
    base = str(websocket.url).split("/v1/device/session", maxsplit=1)[0]
    if base.startswith("wss://"):
        base = "https://" + base.removeprefix("wss://")
    elif base.startswith("ws://"):
        base = "http://" + base.removeprefix("ws://")
    return base + stream_path


async def _stream_music_pcm(
    path: Path,
    ffmpeg_binary: str,
) -> AsyncIterator[bytes]:
    process = await asyncio.create_subprocess_exec(
        ffmpeg_binary,
        "-v",
        "error",
        "-nostdin",
        "-i",
        str(path),
        "-f",
        "s16le",
        "-acodec",
        "pcm_s16le",
        "-ac",
        "1",
        "-ar",
        str(SAMPLE_RATE_OUT),
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        if process.stdout is None:
            return
        while True:
            chunk = await process.stdout.read(9600)
            if not chunk:
                break
            yield chunk
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=2)
            except TimeoutError:
                process.kill()
                await process.wait()


async def _stream_greeting(websocket: WebSocket) -> None:
    await _send_state(websocket, "speaking")
    await websocket.send_json(
        {
            "type": "audio_start",
            "turn_id": "boot-greeting",
            "sample_rate": SAMPLE_RATE_OUT,
            "channels": 1,
            "format": "s16le",
        }
    )
    try:
        async for audio_chunk in websocket.app.state.tts.synthesize(BOOT_GREETING):
            if audio_chunk:
                await websocket.send_bytes(audio_chunk)
    except Exception as exc:  # noqa: BLE001 - protocol boundary
        LOGGER.warning("greeting_tts_failed code=%s", type(exc).__name__)
        await _send_error(websocket, "tts_error", "speech synthesis failed")
        await _send_state(websocket, "idle")
        return
    await websocket.send_json({"type": "audio_end", "turn_id": "boot-greeting"})
    await _send_state(websocket, "idle")


async def _send_state(websocket: WebSocket, state: str) -> None:
    await websocket.send_json({"type": "state", "state": state})


async def _send_error(
    websocket: WebSocket,
    code: str,
    message: str,
    recoverable: bool = True,
) -> None:
    await websocket.send_json(
        {
            "type": "error",
            "code": code,
            "message": message,
            "recoverable": recoverable,
        }
    )


app = create_app()
