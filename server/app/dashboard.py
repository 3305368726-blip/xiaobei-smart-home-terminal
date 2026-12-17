from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.dashboard_auth import DashboardAuth
from app.home import HomeController, HomeError, HomeNotFoundError

router = APIRouter(prefix="/v1/dashboard")


class LoginBody(BaseModel):
    password: str


class ApplianceStateBody(BaseModel):
    on: bool


class SimulationBody(BaseModel):
    occupied: bool
    dark: bool


class AutomationBody(BaseModel):
    auto_light_enabled: bool | None = None
    auto_vacuum_enabled: bool | None = None
    auto_purifier_enabled: bool | None = None
    purifier_aqi_threshold: int | None = None
    dark_threshold_raw: int | None = None
    dark_when: str | None = None
    occupancy_off_delay_seconds: int | None = None


@router.get("/auth")
async def auth_status(request: Request) -> dict[str, bool]:
    auth = _auth(request)
    return {
        "configured": auth.configured,
        "authenticated": _is_authenticated(request, auth),
    }


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response) -> dict[str, bool]:
    auth = _auth(request)
    if not auth.configured:
        raise HTTPException(status_code=503, detail="dashboard authentication is not configured")
    now = datetime.now(UTC)
    client_key = request.client.host if request.client else "unknown"
    if not auth.limiter.allow(client_key, now):
        raise HTTPException(status_code=429, detail="too many login attempts")
    if not auth.verify_password(body.password):
        auth.limiter.record_failure(client_key, now)
        raise HTTPException(status_code=401, detail="invalid password")
    auth.limiter.record_success(client_key)
    token = auth.issue_session(now)
    if token is None:
        raise HTTPException(status_code=503, detail="dashboard authentication is unavailable")
    response.set_cookie(
        auth.cookie_name,
        token,
        max_age=auth.ttl_seconds,
        httponly=True,
        secure=auth.cookie_secure,
        samesite="strict",
        path="/",
    )
    return {"authenticated": True}


@router.post("/logout")
async def logout(request: Request, response: Response) -> dict[str, bool]:
    _require_csrf(request)
    auth = _auth(request)
    response.delete_cookie(
        auth.cookie_name,
        path="/",
        httponly=True,
        secure=auth.cookie_secure,
        samesite="strict",
    )
    return {"authenticated": False}


@router.get("/state")
async def dashboard_state(request: Request) -> dict[str, object]:
    _require_session(request)
    return _home(request).snapshot()


@router.post("/appliances/{appliance_id}/state")
async def set_appliance_state(
    appliance_id: str,
    body: ApplianceStateBody,
    request: Request,
) -> dict[str, object]:
    _require_session(request)
    _require_csrf(request)
    home = _home(request)
    try:
        home.set_appliance_state(
            appliance_id,
            body.on,
            source="dashboard",
            now=datetime.now(UTC),
        )
    except HomeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HomeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return home.snapshot()


@router.post("/rooms/{room_id}/simulation")
async def set_room_simulation(
    room_id: str,
    body: SimulationBody,
    request: Request,
) -> dict[str, object]:
    _require_session(request)
    _require_csrf(request)
    home = _home(request)
    try:
        home.set_simulation(
            room_id,
            occupied=body.occupied,
            dark=body.dark,
            now=datetime.now(UTC),
        )
    except HomeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HomeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return home.snapshot()


@router.patch("/automation")
async def update_automation(
    body: AutomationBody,
    request: Request,
) -> dict[str, object]:
    _require_session(request)
    _require_csrf(request)
    home = _home(request)
    try:
        home.update_automation(
            auto_light_enabled=body.auto_light_enabled,
            auto_vacuum_enabled=body.auto_vacuum_enabled,
            auto_purifier_enabled=body.auto_purifier_enabled,
            purifier_aqi_threshold=body.purifier_aqi_threshold,
            dark_threshold_raw=body.dark_threshold_raw,
            dark_when=body.dark_when,
            occupancy_off_delay_seconds=body.occupancy_off_delay_seconds,
            now=datetime.now(UTC),
        )
    except HomeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return home.snapshot()


@router.websocket("/stream")
async def dashboard_stream(websocket: WebSocket) -> None:
    auth: DashboardAuth = websocket.app.state.dashboard_auth
    token = websocket.cookies.get(auth.cookie_name, "")
    if not auth.configured or not auth.verify_session(token, datetime.now(UTC)):
        await websocket.close(code=4401, reason="unauthorized")
        return
    await websocket.accept()
    home: HomeController = websocket.app.state.home
    last_fingerprint: str | None = None
    last_sent_at = 0.0
    try:
        while True:
            snapshot = home.snapshot()
            comparable = {key: value for key, value in snapshot.items() if key != "server_time"}
            fingerprint = json.dumps(comparable, ensure_ascii=False, sort_keys=True)
            now_monotonic = asyncio.get_running_loop().time()
            if fingerprint != last_fingerprint or now_monotonic - last_sent_at >= 1.0:
                await websocket.send_json({"type": "snapshot", "data": snapshot})
                last_fingerprint = fingerprint
                last_sent_at = now_monotonic
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=0.5)
                if message["type"] == "websocket.disconnect":
                    return
            except TimeoutError:
                continue
    except WebSocketDisconnect:
        return


def _auth(request: Request) -> DashboardAuth:
    return request.app.state.dashboard_auth


def _home(request: Request) -> HomeController:
    return request.app.state.home


def _is_authenticated(request: Request, auth: DashboardAuth) -> bool:
    token = request.cookies.get(auth.cookie_name, "")
    return auth.verify_session(token, datetime.now(UTC))


def _require_session(request: Request) -> None:
    auth = _auth(request)
    if not auth.configured:
        raise HTTPException(status_code=503, detail="dashboard authentication is not configured")
    if not _is_authenticated(request, auth):
        raise HTTPException(status_code=401, detail="authentication required")


def _require_csrf(request: Request) -> None:
    if request.headers.get("x-xiaobei-csrf") != "1":
        raise HTTPException(status_code=403, detail="missing dashboard request header")
