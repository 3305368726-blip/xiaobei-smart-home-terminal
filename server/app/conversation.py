from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.commands import HomeCommandHandler
from app.devices import DeviceRecord, DeviceRegistry
from app.display_commands import DisplayCommandHandler
from app.home import HomeController
from app.music import MusicService, MusicTrack
from app.telemetry import DeviceTelemetry, TelemetryStore

SYSTEM_PROMPT = """你是智能家居语音助手“小鱼”。
用友好、自然、简洁的中文回答，不假装真人，不使用客服腔。
每次回答1到4句，不使用Markdown、表情符号、网页链接或长列表。
家庭传感器信息只依据提供的实时快照回答；没有数据、终端离线或数据过期时，必须明确说数据暂不可用，不得猜测。
家庭电器状态只依据系统提供的状态回答，不要声称已经执行了未由系统确认的开关操作。
涉及生命危险、违法犯罪或火灾时，提示联系身边可信任的人并拨打120、110或119。
"""

_WEATHER_PATTERN = re.compile(r"天气|温度|下雨|降雨|冷不冷|热不热")
_TIME_PATTERN = re.compile(
    r"现在几点|当前时间|今天(?:是)?几号|今天.*星期几|(?:现在|今天).*?(?:日期|时间)"
)
_TEMPERATURE_PATTERN = re.compile(r"温度|湿度|温湿度|多少度|几度|冷|热")
_AIR_PATTERN = re.compile(r"空气|co2|二氧化碳|tvoc|甲醛|hcho|aqi", re.IGNORECASE)
_LIGHT_PATTERN = re.compile(r"光照|光线|亮度|多亮")
_MOTION_PATTERN = re.compile(r"有人|人体|移动|pir|动静", re.IGNORECASE)
_GENERIC_SENSOR_PATTERN = re.compile(r"传感器|环境|家里状态|房间状态")


@dataclass(frozen=True)
class ConversationAnswer:
    text: str
    history: list[dict[str, str]]
    last_appliance_id: str | None = None
    music_action: str | None = None
    music_track_id: str | None = None
    music_title: str | None = None
    music_stream_path: str | None = None
    display_action: str | None = None
    show_answer: bool = True


class ConversationService:
    def __init__(
        self,
        *,
        chat: object,
        weather: object,
        telemetry: TelemetryStore,
        registry: DeviceRegistry,
        home: HomeController | None = None,
        music: MusicService | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.chat = chat
        self.weather = weather
        self.telemetry = telemetry
        self.registry = registry
        self.home = home
        self.music = music
        self.home_commands = HomeCommandHandler(home) if home is not None else None
        self.display_commands = DisplayCommandHandler()
        self.now = now or (lambda: datetime.now(ZoneInfo("Asia/Shanghai")))

    async def answer(
        self,
        text: str,
        *,
        history: Sequence[dict[str, str]],
        device_id: str,
        last_appliance_id: str | None = None,
    ) -> ConversationAnswer:
        current = self.now()
        if self.music is not None:
            music_command = self.music.handle_command(text, device_id)
            if music_command is not None:
                return self._with_history(
                    text,
                    music_command.reply,
                    history,
                    last_appliance_id=last_appliance_id,
                    music_action=music_command.action,
                    music_track=music_command.track,
                )
        display_command = self.display_commands.handle(text)
        if display_command is not None:
            return self._with_history(
                text,
                display_command.text,
                history,
                last_appliance_id=last_appliance_id,
                display_action=display_command.mode,
                show_answer=False,
            )
        if self.home_commands is not None:
            outcome = self.home_commands.handle(
                text,
                current_device_id=device_id,
                last_appliance_id=last_appliance_id,
                now=current,
            )
            if outcome is not None:
                return self._with_history(
                    text,
                    outcome.text,
                    history,
                    last_appliance_id=outcome.last_appliance_id,
                )

        sensor_reply = self._answer_sensor_question(
            text,
            current_device_id=device_id,
            now=current,
        )
        if sensor_reply is not None:
            return self._with_history(
                text,
                sensor_reply,
                history,
                last_appliance_id=last_appliance_id,
            )

        live_context: list[str] = []
        if _TIME_PATTERN.search(text):
            local_time = current.astimezone(ZoneInfo("Asia/Shanghai"))
            live_context.append(local_time.strftime("当前时间是%Y年%m月%d日 %H:%M"))
        if _WEATHER_PATTERN.search(text):
            live_context.append(await self.weather.current_summary())

        context = "\n".join(live_context) if live_context else "无额外实时环境信息。"
        sensor_context = (
            self._home_layout_sensor_context(current)
            if self.home is not None
            else self._home_sensor_context(current)
        )
        appliance_context = (
            self.home.appliance_context(now=current)
            if self.home is not None
            else "暂无家庭电器状态。"
        )
        user_prompt = (
            f"实时信息：\n{context}\n\n"
            f"家庭传感器快照：\n{sensor_context}\n\n"
            f"家庭电器状态：\n{appliance_context}\n\n"
            f"用户问题：{text.strip()}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *list(history),
            {"role": "user", "content": user_prompt},
        ]
        reply = await self.chat.reply(messages)
        return self._with_history(
            text,
            reply,
            history,
            last_appliance_id=last_appliance_id,
        )

    def _answer_sensor_question(
        self,
        text: str,
        *,
        current_device_id: str,
        now: datetime,
    ) -> str | None:
        if not any(
            pattern.search(text)
            for pattern in (
                _TEMPERATURE_PATTERN,
                _AIR_PATTERN,
                _LIGHT_PATTERN,
                _MOTION_PATTERN,
                _GENERIC_SENSOR_PATTERN,
            )
        ):
            return None

        if self.home is not None:
            return self._answer_home_layout_sensor_question(
                text,
                current_device_id=current_device_id,
                now=now,
            )

        record = self._target_device(text, current_device_id)
        if record is None:
            return "没有找到对应的房间终端。"
        snapshot = self.telemetry.latest(record.device_id, now=now)
        if snapshot is None or snapshot.is_stale(
            now, stale_seconds=self.telemetry.stale_seconds
        ):
            return f"{record.room}的传感器数据暂时不可用。"

        if _AIR_PATTERN.search(text):
            return self._air_answer(record, snapshot)
        if _MOTION_PATTERN.search(text):
            return self._motion_answer(record, snapshot)
        if _LIGHT_PATTERN.search(text):
            return self._light_answer(record, snapshot)
        if _TEMPERATURE_PATTERN.search(text):
            return self._temperature_answer(record, snapshot)
        return self._all_sensor_answer(record, snapshot)

    def _answer_home_layout_sensor_question(
        self,
        text: str,
        *,
        current_device_id: str,
        now: datetime,
    ) -> str:
        assert self.home is not None
        snapshot = self.home.snapshot(now=now)
        room_config = self.home.find_room(text)
        if room_config is None:
            room_config = self.home.room_for_device(current_device_id)
        if room_config is None:
            return "没有找到对应的房间终端。"
        room = next(
            (item for item in snapshot["rooms"] if item["room_id"] == room_config.room_id),
            None,
        )
        if room is None:
            return f"{room_config.name}的传感器数据暂时不可用。"

        if _AIR_PATTERN.search(text):
            return self._home_layout_air_answer(room)
        if _MOTION_PATTERN.search(text):
            return self._home_layout_motion_answer(room)
        if _LIGHT_PATTERN.search(text):
            return self._home_layout_light_answer(room)
        if _TEMPERATURE_PATTERN.search(text):
            return self._home_layout_temperature_answer(room)
        return (
            self._home_layout_temperature_answer(room)
            + self._home_layout_air_answer(room)
            + self._home_layout_light_answer(room)
            + self._home_layout_motion_answer(room)
        )

    def _home_layout_temperature_answer(self, room: dict[str, Any]) -> str:
        temperature = room.get("temperature_c")
        humidity = room.get("humidity_pct")
        if temperature is None and humidity is None:
            return f"{room['name']}的温湿度数据暂时不可用。"
        suffix = "（模拟数据）" if room.get("source") == "simulation" else ""
        return (
            f"{room['name']}当前温度{_number(temperature)}摄氏度，"
            f"湿度{_number(humidity)}%{suffix}。"
        )

    def _home_layout_air_answer(self, room: dict[str, Any]) -> str:
        if room.get("aqi") is None:
            return f"{room['name']}暂未接入空气质量传感器。"
        suffix = "（模拟数据）" if room.get("source") == "simulation" else ""
        return (
            f"{room['name']}当前空气质量指数{_number(room.get('aqi'))}，"
            f"eCO₂ {_number(room.get('eco2_ppm'))} ppm，"
            f"TVOC {_number(room.get('tvoc_mg_m3'))} mg/m³，"
            f"甲醛{_number(room.get('hcho_mg_m3'))} mg/m³{suffix}。"
        )

    def _home_layout_light_answer(self, room: dict[str, Any]) -> str:
        light = room.get("light", {})
        if not light.get("valid"):
            return f"{room['name']}的光照数据暂时不可用。"
        suffix = "（模拟数据）" if room.get("source") == "simulation" else ""
        return (
            f"{room['name']}当前光照ADC {_number(light.get('raw'))}，"
            f"约{_number(light.get('millivolts'))}毫伏{suffix}。"
        )

    def _home_layout_motion_answer(self, room: dict[str, Any]) -> str:
        occupancy = room.get("occupancy", {})
        if not occupancy.get("available"):
            return f"{room['name']}的人体状态暂时不可用。"
        state = "检测到有人" if occupancy.get("present") else "未检测到有人"
        suffix = "（模拟）" if occupancy.get("source") == "simulation" else ""
        return f"{room['name']}当前{state}{suffix}。"

    def _home_layout_sensor_context(self, now: datetime) -> str:
        assert self.home is not None
        snapshot = self.home.snapshot(now=now)
        lines: list[str] = []
        for room in snapshot["rooms"]:
            parts = [self._home_layout_temperature_answer(room)]
            if room.get("aqi") is not None:
                parts.append(self._home_layout_air_answer(room))
            if room.get("light", {}).get("valid"):
                parts.append(self._home_layout_light_answer(room))
            if room.get("occupancy", {}).get("available"):
                parts.append(self._home_layout_motion_answer(room))
            lines.append(f"{room['name']}：{''.join(parts)}")
        return "\n".join(lines) if lines else "暂无传感器数据。"

    def _target_device(self, text: str, current_device_id: str) -> DeviceRecord | None:
        room_matches = [
            record
            for record in self.registry.records
            if record.enabled and record.room in text
        ]
        if room_matches:
            room_matches.sort(key=lambda item: len(item.room), reverse=True)
            return room_matches[0]
        return self.registry.get(current_device_id)

    def _temperature_answer(self, record: DeviceRecord, snapshot: DeviceTelemetry) -> str:
        sensor = snapshot.sensors.get("dht22", {})
        if not sensor.get("valid"):
            return f"{record.room}的温湿度数据暂时不可用。"
        return (
            f"{record.room}当前温度{_number(sensor.get('temperature_c'))}摄氏度，"
            f"湿度{_number(sensor.get('humidity_pct'))}%。"
        )

    def _air_answer(self, record: DeviceRecord, snapshot: DeviceTelemetry) -> str:
        sensor = snapshot.sensors.get("cjs701", {})
        if not sensor.get("valid"):
            return f"{record.room}的空气质量数据暂时不可用。"
        return (
            f"{record.room}当前空气质量指数{_number(sensor.get('aqi'))}，"
            f"eCO₂ {_number(sensor.get('eco2_ppm'))} ppm，"
            f"TVOC {_number(sensor.get('tvoc_mg_m3'))} mg/m³，"
            f"甲醛{_number(sensor.get('hcho_mg_m3'))} mg/m³。"
        )

    def _light_answer(self, record: DeviceRecord, snapshot: DeviceTelemetry) -> str:
        sensor = snapshot.sensors.get("light", {})
        if not sensor.get("valid"):
            return f"{record.room}的光照数据暂时不可用。"
        return (
            f"{record.room}当前光照ADC {_number(sensor.get('raw'))}，"
            f"约{_number(sensor.get('millivolts'))}毫伏。"
        )

    def _motion_answer(self, record: DeviceRecord, snapshot: DeviceTelemetry) -> str:
        sensor = snapshot.sensors.get("motion", {})
        if not sensor.get("valid"):
            return f"{record.room}的人体状态暂时不可用。"
        if sensor.get("detected"):
            return f"{record.room}当前检测到有人。"
        return f"{record.room}当前未检测到有人。"

    def _all_sensor_answer(self, record: DeviceRecord, snapshot: DeviceTelemetry) -> str:
        parts = [
            self._temperature_answer(record, snapshot),
            self._air_answer(record, snapshot),
            self._light_answer(record, snapshot),
            self._motion_answer(record, snapshot),
        ]
        return "".join(parts)

    def _home_sensor_context(self, now: datetime) -> str:
        lines: list[str] = []
        for record in self.registry.records:
            if not record.enabled:
                continue
            snapshot = self.telemetry.latest(record.device_id, now=now)
            if snapshot is None or snapshot.is_stale(
                now, stale_seconds=self.telemetry.stale_seconds
            ):
                lines.append(f"{record.room}（{record.device_id}）：数据暂不可用")
                continue
            lines.append(
                f"{record.room}（{record.device_id}）："
                f"{self._all_sensor_answer(record, snapshot)}"
            )
        return "\n".join(lines) if lines else "暂无传感器数据。"

    def _with_history(
        self,
        text: str,
        reply: str,
        history: Sequence[dict[str, str]],
        *,
        last_appliance_id: str | None = None,
        music_action: str | None = None,
        music_track: MusicTrack | None = None,
        display_action: str | None = None,
        show_answer: bool = True,
    ) -> ConversationAnswer:
        updated_history = [
            *list(history),
            {"role": "user", "content": text.strip()},
            {"role": "assistant", "content": reply},
        ][-12:]
        return ConversationAnswer(
            text=reply,
            history=updated_history,
            last_appliance_id=last_appliance_id,
            music_action=music_action,
            music_track_id=music_track.track_id if music_track else None,
            music_title=music_track.title if music_track else None,
            music_stream_path=music_track.stream_path if music_track else None,
            display_action=display_action,
            show_answer=show_answer,
        )


def _number(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return "未知"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)
