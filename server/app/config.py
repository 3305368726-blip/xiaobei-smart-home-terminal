from __future__ import annotations

import os
from dataclasses import dataclass

from app.security import hash_token


@dataclass(frozen=True)
class Settings:
    device_id: str = "xiaobei-01"
    device_token_hash: str = ""
    deepseek_api_key: str = ""
    home_id: str = "home-01"
    device_registry_path: str = "/etc/xiaobei/devices.json"
    home_config_path: str = ""
    home_state_path: str = ""
    mqtt_enabled: bool = False
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_gateway_username: str = "gateway"
    mqtt_gateway_password: str = ""
    telemetry_stale_seconds: int = 15
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    weather_base_url: str = "https://api.open-meteo.com"
    weather_latitude: float = 31.4912
    weather_longitude: float = 120.3119
    weather_location_name: str = "无锡"
    per_minute_limit: int = 5
    per_day_limit: int = 120
    max_audio_seconds: int = 15
    session_idle_seconds: int = 1800
    dashboard_password_hash: str = ""
    dashboard_session_secret: str = ""
    dashboard_cookie_secure: bool = True
    dashboard_session_seconds: int = 43200
    music_enabled: bool = True
    music_dir: str = "/opt/xiaobei/music"
    ffmpeg_binary: str = "/usr/bin/ffmpeg"
    display_font_path: str = (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    )
    display_max_pages: int = 4

    @classmethod
    def from_env(cls) -> Settings:
        device_id = os.environ.get("XIAOBEI_DEVICE_ID", "xiaobei-01")
        raw_token = os.environ.get("XIAOBEI_DEVICE_TOKEN", "")
        token_hash = os.environ.get("XIAOBEI_DEVICE_TOKEN_HASH", "").strip()
        if raw_token and token_hash:
            raise ValueError("set only one of XIAOBEI_DEVICE_TOKEN or XIAOBEI_DEVICE_TOKEN_HASH")
        if not token_hash and raw_token:
            token_hash = hash_token(raw_token)
        registry_path = os.environ.get(
            "XIAOBEI_DEVICE_REGISTRY_PATH", "/etc/xiaobei/devices.json"
        )
        if not token_hash and not registry_path:
            raise ValueError(
                "XIAOBEI_DEVICE_REGISTRY_PATH or XIAOBEI_DEVICE_TOKEN_HASH is required"
            )

        api_key = os.environ.get("DEEPSEEK_API_KEY", "")
        if not api_key:
            raise ValueError("DEEPSEEK_API_KEY is required")

        return cls(
            device_id=device_id,
            device_token_hash=token_hash,
            deepseek_api_key=api_key,
            home_id=os.environ.get("XIAOBEI_HOME_ID", "home-01"),
            device_registry_path=registry_path,
            home_config_path=os.environ.get(
                "XIAOBEI_HOME_CONFIG", "/etc/xiaobei/home.json"
            ),
            home_state_path=os.environ.get(
                "XIAOBEI_HOME_STATE_PATH", "/var/lib/xiaobei/home-state.json"
            ),
            mqtt_enabled=os.environ.get("XIAOBEI_MQTT_ENABLED", "1")
            not in {"0", "false", "False"},
            mqtt_host=os.environ.get("XIAOBEI_MQTT_HOST", "127.0.0.1"),
            mqtt_port=int(os.environ.get("XIAOBEI_MQTT_PORT", "1883")),
            mqtt_gateway_username=os.environ.get(
                "XIAOBEI_MQTT_GATEWAY_USERNAME", "gateway"
            ),
            mqtt_gateway_password=os.environ.get("XIAOBEI_MQTT_GATEWAY_PASSWORD", ""),
            telemetry_stale_seconds=int(
                os.environ.get("XIAOBEI_TELEMETRY_STALE_SECONDS", "15")
            ),
            deepseek_base_url=os.environ.get(
                "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
            ).rstrip("/"),
            deepseek_model=os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"),
            weather_base_url=os.environ.get(
                "WEATHER_BASE_URL", "https://api.open-meteo.com"
            ).rstrip("/"),
            weather_latitude=float(
                os.environ.get("WEATHER_LATITUDE", "31.4912")
            ),
            weather_longitude=float(
                os.environ.get("WEATHER_LONGITUDE", "120.3119")
            ),
            weather_location_name=os.environ.get("WEATHER_LOCATION_NAME", "无锡"),
            per_minute_limit=int(os.environ.get("XIAOBEI_PER_MINUTE", "5")),
            per_day_limit=int(os.environ.get("XIAOBEI_PER_DAY", "120")),
            max_audio_seconds=int(os.environ.get("XIAOBEI_MAX_AUDIO_SECONDS", "15")),
            session_idle_seconds=int(os.environ.get("XIAOBEI_SESSION_IDLE_SECONDS", "1800")),
            dashboard_password_hash=os.environ.get(
                "XIAOBEI_DASHBOARD_PASSWORD_HASH", ""
            ),
            dashboard_session_secret=os.environ.get(
                "XIAOBEI_SESSION_SECRET", ""
            ),
            dashboard_cookie_secure=os.environ.get(
                "XIAOBEI_DASHBOARD_COOKIE_SECURE", "1"
            )
            not in {"0", "false", "False"},
            dashboard_session_seconds=int(
                os.environ.get("XIAOBEI_DASHBOARD_SESSION_SECONDS", "43200")
            ),
            music_enabled=os.environ.get("XIAOBEI_MUSIC_ENABLED", "1")
            not in {"0", "false", "False"},
            music_dir=os.environ.get("XIAOBEI_MUSIC_DIR", "/opt/xiaobei/music"),
            ffmpeg_binary=os.environ.get("XIAOBEI_FFMPEG_BINARY", "/usr/bin/ffmpeg"),
            display_font_path=os.environ.get(
                "XIAOBEI_DISPLAY_FONT_PATH",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            ),
            display_max_pages=int(
                os.environ.get("XIAOBEI_DISPLAY_MAX_PAGES", "4")
            ),
        )
