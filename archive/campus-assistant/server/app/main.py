"""Archived campus-assistant FastAPI application."""
from __future__ import annotations

import asyncio
import hmac
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.config import Settings
from app.conversation import ConversationService
from app.dashboard import MOTHERSHIP_HTML
from app.deepseek import DeepSeekClient
from app.knowledge import KnowledgeBase
from app.mothership import AdminSessions, MothershipError, MothershipManager
from app.protocol import ProtocolError, parse_client_event
from app.security import RateLimiter, verify_device_token
from app.session import ActiveTurn, FailureGate, SessionStore, pcm_to_wav
from app.weather import WeatherClient

LOGGER = logging.getLogger("xiaobei")
SAMPLE_RATE_IN = 16000
SAMPLE_RATE_OUT = 24000
MIN_UTTERANCE_MS = 500
BOOT_GREETING = "很高兴见到你"
ADMIN_COOKIE = "xiaobei_admin"
ADMIN_CSRF_COOKIE = "xiaobei_csrf"


def _resolve_knowledge_path(path: str) -> Path:
    configured = Path(path)
    if configured.is_absolute():
        return configured
    return Path(__file__).resolve().parents[1] / configured


def create_app(
    *,
    settings: Settings | None = None,
    asr: Any | None = None,
    conversation: ConversationService | None = None,
    tts: Any | None = None,
    sessions: SessionStore | None = None,
    rate_limiter: RateLimiter | None = None,
    failure_gate: FailureGate | None = None,
) -> FastAPI:
    resolved_settings = settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal resolved_settings
        owned: list[Any] = []
        if resolved_settings is None:
            resolved_settings = Settings.from_env()

        if asr is None or conversation is None or tts is None:
            deepseek = DeepSeekClient(
                api_key=resolved_settings.deepseek_api_key,
                base_url=resolved_settings.deepseek_base_url,
                model=resolved_settings.deepseek_model,
            )
            owned.append(deepseek)
            weather = WeatherClient(base_url=resolved_settings.weather_base_url)
            owned.append(weather)
            active_asr = asr or deepseek
            active_tts = tts or deepseek
            active_conversation = conversation or ConversationService(
                chat=deepseek,
                weather=weather,
                knowledge=KnowledgeBase.from_file(
                    _resolve_knowledge_path(resolved_settings.knowledge_path)
                ),
            )
        else:
            active_asr = asr
            active_tts = tts
            active_conversation = conversation

        app.state.settings = resolved_settings
        app.state.asr = active_asr
        app.state.conversation = active_conversation
        app.state.tts = active_tts
        app.state.sessions = sessions or SessionStore(
            idle_seconds=resolved_settings.session_idle_seconds
        )
        app.state.rate_limiter = rate_limiter or RateLimiter(
            per_minute=resolved_settings.per_minute_limit,
            per_day=resolved_settings.per_day_limit,
        )
        app.state.failure_gate = failure_gate or FailureGate()
        app.state.mothership = MothershipManager()
        app.state.admin_sessions = AdminSessions(resolved_settings.admin_token_hash)
        try:
            yield
        finally:
            for resource in reversed(owned):
                close = getattr(resource, "aclose", None)
                if close is not None:
                    await close()

    app = FastAPI(title="Xiaobei Campus Assistant", version="0.5.0", lifespan=lifespan)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> dict[str, str]:
        return {"status": "ready"}

    @app.get("/mothership", response_class=HTMLResponse)
    async def mothership_page() -> HTMLResponse:
        return HTMLResponse(MOTHERSHIP_HTML)

    @app.post("/mothership/login")
    async def mothership_login(request: Request) -> JSONResponse:
        admin_sessions: AdminSessions = request.app.state.admin_sessions
        if not admin_sessions.enabled:
            raise HTTPException(status_code=503, detail="administrator login is not configured")
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="invalid JSON") from exc
        password = payload.get("password") if isinstance(payload, dict) else None
        if not isinstance(password, str) or not password:
            raise HTTPException(status_code=400, detail="password is required")
        try:
            session_id, session = admin_sessions.login(password)
        except PermissionError as exc:
            await asyncio.sleep(0.15)
            raise HTTPException(status_code=401, detail="invalid password") from exc
        settings_value: Settings = request.app.state.settings
        response = JSONResponse({"status": "ok", "csrf_token": session.csrf_token})
        response.set_cookie(
            ADMIN_COOKIE,
            session_id,
            max_age=8 * 60 * 60,
            httponly=True,
            secure=settings_value.admin_cookie_secure,
            samesite="strict",
            path="/",
        )
        response.set_cookie(
            ADMIN_CSRF_COOKIE,
            session.csrf_token,
            max_age=8 * 60 * 60,
            httponly=False,
            secure=settings_value.admin_cookie_secure,
            samesite="strict",
            path="/",
        )
        return response

    @app.post("/mothership/logout")
    async def mothership_logout(request: Request) -> Response:
        session = _admin_session(request)
        _verify_csrf(request, session.csrf_token)
        request.app.state.admin_sessions.logout(request.cookies.get(ADMIN_COOKIE))
        response = Response(status_code=204)
        response.delete_cookie(ADMIN_COOKIE, path="/")
        response.delete_cookie(ADMIN_CSRF_COOKIE, path="/")
        return response

    @app.get("/v1/mothership/status")
    async def mothership_status(request: Request) -> dict[str, Any]:
        session = _admin_session(request)
        manager: MothershipManager = request.app.state.mothership
        return {**manager.status(), "csrf_token": session.csrf_token}

    @app.post("/v1/mothership/command")
    async def mothership_command(request: Request) -> JSONResponse:
        session = _admin_session(request)
        _verify_csrf(request, session.csrf_token)
        try:
            payload = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="invalid JSON") from exc
        action = payload.get("action") if isinstance(payload, dict) else None
        if not isinstance(action, str):
            raise HTTPException(status_code=400, detail="action is required")
        manager: MothershipManager = request.app.state.mothership
        try:
            command_id = await manager.send_command(action)
        except MothershipError as exc:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "message": str(exc)},
            ) from exc
        return JSONResponse({"status": "accepted", "command_id": command_id}, status_code=202)

    @app.websocket("/v1/device/session")
    async def device_session(websocket: WebSocket) -> None:
        await websocket.accept()
        settings_value: Settings = websocket.app.state.settings
        authorization = websocket.headers.get("authorization", "")
        supplied_token = (
            authorization.removeprefix("Bearer ").strip()
            if authorization.startswith("Bearer ")
            else ""
        )
        if not supplied_token or not verify_device_token(
            settings_value.device_token_hash, supplied_token
        ):
            await websocket.close(code=4401, reason="unauthorized")
            return

        hello_received = False
        mothership_attached = False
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
                        active_turn.append(message["bytes"], max_bytes=max_bytes)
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
                    if event.payload.get("device_id") != settings_value.device_id:
                        await _send_error(
                            websocket, "device_mismatch", "device is not allowed", False
                        )
                        await websocket.close(code=4403)
                        return
                    hello_received = True
                    await websocket.app.state.mothership.attach(websocket)
                    mothership_attached = True
                    LOGGER.info(
                        "device_ready device_id=%s fw_version=%s",
                        settings_value.device_id,
                        str(event.payload.get("fw_version", "unknown"))[:24],
                    )
                    await websocket.send_json({"type": "ready", "session_id": session_id})
                    await _send_state(websocket, "idle")
                    continue

                if not hello_received:
                    await _send_error(websocket, "hello_required", "send hello first")
                    continue

                if event.type in {"mothership_state", "mothership_ack"}:
                    await websocket.app.state.mothership.handle_device_event(
                        event, datetime.now(UTC)
                    )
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
                            websocket,
                            "turn_busy",
                            "finish or cancel the active turn first",
                        )
                        continue
                    greeting_played = True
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
                        async for audio_chunk in websocket.app.state.tts.synthesize(
                            BOOT_GREETING
                        ):
                            if audio_chunk:
                                await websocket.send_bytes(audio_chunk)
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("greeting_tts_failed code=%s", type(exc).__name__)
                        await _send_error(
                            websocket, "tts_error", "speech synthesis failed"
                        )
                        await _send_state(websocket, "idle")
                        continue
                    await websocket.send_json(
                        {"type": "audio_end", "turn_id": "boot-greeting"}
                    )
                    await _send_state(websocket, "idle")
                    continue

                if event.type == "clear_conversation":
                    websocket.app.state.sessions.clear(settings_value.device_id)
                    await websocket.send_json({"type": "conversation_cleared"})
                    await _send_state(websocket, "idle")
                    continue

                if event.type == "utterance_start":
                    if active_turn is not None:
                        await _send_error(
                            websocket,
                            "turn_busy",
                            "finish or cancel the active turn first",
                        )
                        continue
                    now = datetime.now(UTC)
                    if not websocket.app.state.failure_gate.allow(settings_value.device_id, now):
                        await _send_error(
                            websocket,
                            "failure_cooldown",
                            "too many failures; wait before retrying",
                            True,
                        )
                        await _send_state(websocket, "idle")
                        continue
                    if not websocket.app.state.rate_limiter.allow(settings_value.device_id, now):
                        await _send_error(websocket, "rate_limited", "turn limit reached", True)
                        await _send_state(websocket, "idle")
                        continue
                    active_turn = ActiveTurn(turn_id=str(event.payload["turn_id"]))
                    LOGGER.info("turn_started turn_id=%s", active_turn.turn_id)
                    await _send_state(websocket, "recording")
                    continue

                if event.type == "utterance_cancel":
                    if active_turn is None or event.payload["turn_id"] != active_turn.turn_id:
                        await _send_error(websocket, "turn_mismatch", "no matching active turn")
                        continue
                    active_turn = None
                    websocket.app.state.sessions.clear(settings_value.device_id)
                    await websocket.send_json({"type": "conversation_cleared"})
                    await _send_state(websocket, "idle")
                    continue

                if event.type == "utterance_end":
                    if active_turn is None or event.payload["turn_id"] != active_turn.turn_id:
                        await _send_error(websocket, "turn_mismatch", "no matching active turn")
                        continue
                    duration_ms = int(event.payload.get("duration_ms", 0))
                    if (
                        not MIN_UTTERANCE_MS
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
                        "turn_audio turn_id=%s duration_ms=%d bytes=%d",
                        turn.turn_id,
                        duration_ms,
                        turn.byte_count,
                    )
                    await _send_state(websocket, "thinking")
                    try:
                        transcript = await websocket.app.state.asr.transcribe(pcm_to_wav(turn.pcm))
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("asr_failed code=%s", type(exc).__name__)
                        websocket.app.state.failure_gate.record_failure(
                            settings_value.device_id, datetime.now(UTC)
                        )
                        await _send_error(websocket, "asr_error", "speech recognition failed")
                        await _send_state(websocket, "idle")
                        continue

                    await websocket.send_json(
                        {"type": "asr_final", "turn_id": turn.turn_id, "text": transcript}
                    )
                    LOGGER.info(
                        "asr_ok turn_id=%s chars=%d",
                        turn.turn_id,
                        len(transcript),
                    )
                    now = datetime.now(UTC)
                    history = websocket.app.state.sessions.history(settings_value.device_id, now)
                    try:
                        answer = await websocket.app.state.conversation.answer(
                            transcript, history=history
                        )
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("chat_failed code=%s", type(exc).__name__)
                        websocket.app.state.failure_gate.record_failure(
                            settings_value.device_id, datetime.now(UTC)
                        )
                        await _send_error(
                            websocket, "chat_error", "assistant is temporarily unavailable"
                        )
                        await _send_state(websocket, "idle")
                        continue
                    websocket.app.state.sessions.update(
                        settings_value.device_id, answer.history, now
                    )
                    await websocket.send_json(
                        {
                            "type": "response_text",
                            "turn_id": turn.turn_id,
                            "text": answer.text,
                        }
                    )
                    LOGGER.info(
                        "chat_ok turn_id=%s chars=%d",
                        turn.turn_id,
                        len(answer.text),
                    )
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
                        async for audio_chunk in websocket.app.state.tts.synthesize(answer.text):
                            if audio_chunk:
                                audio_bytes += len(audio_chunk)
                                await websocket.send_bytes(audio_chunk)
                    except Exception as exc:  # noqa: BLE001 - protocol boundary
                        LOGGER.warning("tts_failed code=%s", type(exc).__name__)
                        websocket.app.state.failure_gate.record_failure(
                            settings_value.device_id, datetime.now(UTC)
                        )
                        await _send_error(websocket, "tts_error", "speech synthesis failed")
                        await _send_state(websocket, "idle")
                        continue
                    LOGGER.info(
                        "tts_ok turn_id=%s bytes=%d",
                        turn.turn_id,
                        audio_bytes,
                    )
                    await websocket.send_json({"type": "audio_end", "turn_id": turn.turn_id})
                    await _send_state(websocket, "idle")
                    websocket.app.state.failure_gate.record_success(settings_value.device_id)

        except WebSocketDisconnect:
            return
        finally:
            if mothership_attached:
                await websocket.app.state.mothership.detach(websocket)

    return app


def _admin_session(request: Request):
    session = request.app.state.admin_sessions.authenticate(
        request.cookies.get(ADMIN_COOKIE)
    )
    if session is None:
        raise HTTPException(status_code=401, detail="administrator login required")
    return session


def _verify_csrf(request: Request, expected: str) -> None:
    supplied = request.headers.get("x-csrf-token", "")
    if not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=403, detail="invalid CSRF token")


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
