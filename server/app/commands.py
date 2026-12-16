from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from app.home import ApplianceConfig, HomeController, RoomConfig

_ON_PATTERN = re.compile(r"打开|开启|开一下|开启一下|开(?:灯|空调)(?:吧|一下)?$")
_OFF_PATTERN = re.compile(r"关闭|关掉|关上|关一下|关(?:灯|空调)(?:吧|一下)?$|别开")
_STATUS_PATTERN = re.compile(
    r"开着吗|关着吗|开着没|关着没|开着没有|关着没有|有没有开|"
    r"(?:哪些|哪个).*(?:灯|空调).*开|(?:灯|空调).*状态|哪些.*(?:开着|打开)"
)
_PRONOUN_PATTERN = re.compile(r"它|这个|那个")
_ROOM_WORD_PATTERN = re.compile(
    r"客厅|起居室|主卧|次卧|卧室|厨房|书房|阳台|卫生间|餐厅|儿童房"
)
_ROOM_HINTS = ("这里", "本机")


@dataclass(frozen=True)
class CommandOutcome:
    text: str
    last_appliance_id: str | None


class HomeCommandHandler:
    def __init__(self, home: HomeController) -> None:
        self.home = home

    def handle(
        self,
        text: str,
        *,
        current_device_id: str,
        last_appliance_id: str | None,
        now: datetime,
    ) -> CommandOutcome | None:
        normalized = re.sub(r"[\s，。！？、,.!?]", "", text.strip())
        if not normalized:
            return None

        is_status = bool(_STATUS_PATTERN.search(normalized))
        action = _action_from_text(normalized)
        if not is_status and action is None:
            return None

        kind = _kind_from_text(normalized)
        pronoun = bool(_PRONOUN_PATTERN.search(normalized))
        appliance = self._resolve_appliance(
            normalized,
            current_device_id=current_device_id,
            last_appliance_id=last_appliance_id,
            kind=kind,
            pronoun=pronoun,
        )
        if isinstance(appliance, CommandOutcome):
            return appliance
        if appliance is None:
            return CommandOutcome(
                text=_missing_appliance_reply(normalized, kind, pronoun),
                last_appliance_id=last_appliance_id,
            )

        if is_status:
            state = "打开" if self._appliance_state(appliance.appliance_id) else "关闭"
            return CommandOutcome(
                text=f"{appliance.name}现在{state}着。",
                last_appliance_id=appliance.appliance_id,
            )

        assert action is not None
        current = self._appliance_state(appliance.appliance_id)
        state = self.home.set_appliance_state(
            appliance.appliance_id,
            action,
            source="voice",
            now=now,
        )
        if current == state.on:
            if state.on:
                reply = f"{appliance.name}本来就是打开的。"
            else:
                reply = f"{appliance.name}本来就是关闭的。"
        elif state.on:
            reply = f"已打开{appliance.name}。"
        else:
            reply = f"已关闭{appliance.name}。"
        return CommandOutcome(text=reply, last_appliance_id=appliance.appliance_id)

    def _resolve_appliance(
        self,
        text: str,
        *,
        current_device_id: str,
        last_appliance_id: str | None,
        kind: str | None,
        pronoun: bool,
    ) -> ApplianceConfig | CommandOutcome | None:
        if "哪些" in text and _kind_from_text(text) in {"light", "ac", None}:
            return self._list_on_appliances(kind)
        if pronoun:
            if last_appliance_id:
                try:
                    return self.home.appliance(last_appliance_id)
                except Exception:  # noqa: BLE001 - stale session reference
                    return CommandOutcome(
                        text="我不知道要控制哪个设备，请说清楚房间和设备。",
                        last_appliance_id=None,
                    )
            return CommandOutcome(
                text="请先说要控制哪个房间的灯还是空调。",
                last_appliance_id=None,
            )

        room = self.home.find_room(text)
        if room is None:
            if _ROOM_WORD_PATTERN.search(text):
                return CommandOutcome(
                    text="没有找到这个房间。",
                    last_appliance_id=None,
                )
            if any(hint in text for hint in _ROOM_HINTS) or kind is not None:
                room = self.home.room_for_device(current_device_id)
        if room is None:
            return CommandOutcome(
                text="我不确定你说的是哪个房间，请说客厅、主卧或次卧。",
                last_appliance_id=None,
            )
        if kind is None:
            return CommandOutcome(
                text=f"{room.name}要控制灯还是空调？",
                last_appliance_id=None,
            )
        return self.home.appliance_for(room_id=room.room_id, kind=kind)

    def _list_on_appliances(self, kind: str | None) -> CommandOutcome:
        names = [
            item.appliance.name
            for item in self.home.appliance_states()
            if item.on and (kind is None or item.appliance.kind == kind)
        ]
        if not names:
            label = "灯" if kind == "light" else "空调" if kind == "ac" else "设备"
            return CommandOutcome(
                text=f"目前没有打开的{label}。",
                last_appliance_id=None,
            )
        return CommandOutcome(
            text=f"目前打开的设备有：{'、'.join(names)}。",
            last_appliance_id=None,
        )

    def _appliance_state(self, appliance_id: str) -> bool:
        for item in self.home.appliance_states():
            if item.appliance.appliance_id == appliance_id:
                return item.on
        raise RuntimeError(f"appliance disappeared: {appliance_id}")


def _action_from_text(text: str) -> bool | None:
    if _OFF_PATTERN.search(text):
        return False
    if _ON_PATTERN.search(text):
        return True
    return None


def _kind_from_text(text: str) -> str | None:
    if "空调" in text or "冷气" in text:
        return "ac"
    if "灯" in text:
        return "light"
    return None


def _missing_appliance_reply(text: str, kind: str | None, pronoun: bool) -> str:
    if pronoun:
        return "请先说要控制哪个房间的灯还是空调。"
    if kind == "ac" and ("次卧" in text or "次卧室" in text):
        return "次卧没有可控空调。"
    if kind == "light":
        return "没有找到这个房间的灯。"
    if kind == "ac":
        return "没有找到这个房间的空调。"
    return "没有找到对应的可控设备。"


def find_room_for_text(home: HomeController, text: str) -> RoomConfig | None:
    return home.find_room(text)
